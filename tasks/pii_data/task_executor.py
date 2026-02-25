"""
NER Synthetic Data Generation Pipeline — SyGra Task Executor

Contains all SyGra-facing classes:
- Lambda functions (S1+S2+S3, S6, S7, S8, S9)
- Edge conditions (QG1 router, span extraction router)
- Pre/Post processors for LLM nodes (S4+S5)
- Output generator
"""

import json
import re
import threading
import unicodedata
from typing import Any, Optional

from sygra.core.graph.functions.edge_condition import EdgeCondition
from sygra.core.graph.functions.lambda_function import LambdaFunction
from sygra.core.graph.functions.node_processor import (
    NodePostProcessorWithState,
    NodePreProcessor,
)
from sygra.core.graph.sygra_message import SygraMessage
from sygra.core.graph.sygra_state import SygraState
from sygra.logger.logger_config import logger
from sygra.processors.output_record_generator import BaseOutputGenerator

from tasks.pii_data.noise import inject_noise
from tasks.pii_data.prompt_builder import build_generation_prompt, build_validation_prompt
from tasks.pii_data.sampling import sample_entity_spec, sample_profile
from tasks.pii_data.seed_loader import get_seed_data
from tasks.pii_data.span_utils import extract_spans
from tasks.pii_data.validators import (
    MARKER_PATTERN,
    validate_quality_gate_1,
    validate_quality_gate_2,
)

# Thread-safe counter for sample IDs
_sample_counter_lock = threading.Lock()
_sample_counter = 0

# Global dedup hash set (thread-safe via lock)
_seen_hashes_lock = threading.Lock()
_seen_hashes: set = set()

MAX_QG1_RETRIES = 3


def _next_sample_id() -> str:
    global _sample_counter
    with _sample_counter_lock:
        _sample_counter += 1
        return f"sample_{_sample_counter:06d}"


# ---------------------------------------------------------------------------
# S1 + S2 + S3: Sample Generation Config (Lambda)
# ---------------------------------------------------------------------------
class SampleGenerationConfig(LambdaFunction):
    @staticmethod
    def apply(lambda_node_dict: dict, state: SygraState) -> SygraState:
        """Load seed data (cached), sample profile, sample entity spec, build prompt."""
        seed_data = get_seed_data()

        # S2: Profile sampling
        config = sample_profile(seed_data)

        # S3: Distribution sampling
        entity_spec, near_miss_terms = sample_entity_spec(
            profile=config["profile"],
            language=config["language"],
            generation_mode=config["generation_mode"],
            seed_data=seed_data,
        )

        # Build the LLM prompt for S4+S5
        prompt = build_generation_prompt(
            config=config,
            entity_spec=entity_spec,
            near_miss_terms=near_miss_terms,
            seed_data=seed_data,
        )

        # Write everything to state
        state["domain"] = config["domain"]
        state["domain_name"] = config["domain_name"]
        state["domain_description"] = config["domain_description"]
        state["text_format"] = config["text_format"]
        state["text_format_description"] = config["text_format_description"]
        state["typical_length"] = config["typical_length"]
        state["language"] = config["language"]
        state["language_name"] = config["language_name"]
        state["region"] = config["region"]
        state["script"] = config["script"]
        state["generation_mode"] = config["generation_mode"]
        state["multi_turn"] = config["multi_turn"]
        state["num_turns"] = config["num_turns"]
        state["entity_spec"] = entity_spec
        state["near_miss_terms"] = near_miss_terms
        state["generation_prompt"] = prompt
        state["qg1_retry_count"] = 0
        state["profile"] = config["profile"]

        logger.info(
            f"Generated config: domain={config['domain']}, "
            f"format={config['text_format']}, lang={config['language']}, "
            f"mode={config['generation_mode']}, "
            f"entities={len(entity_spec) if entity_spec else 0}"
        )

        return state


# ---------------------------------------------------------------------------
# S4+S5: Generate Marked Text — Pre/Post Processors for LLM Node
# ---------------------------------------------------------------------------
class GenerateTextPreProcessor(NodePreProcessor):
    def apply(self, state: SygraState) -> SygraState:
        """Ensure generation_prompt is ready for the LLM node."""
        # On retry with validation feedback, append it to the prompt
        feedback = state.get("validation_feedback", "")
        if feedback and state.get("generation_prompt"):
            state["generation_prompt"] += (
                f"\n\n--- FEEDBACK FROM PREVIOUS ATTEMPT ---\n"
                f"Your previous output was rejected for the following reasons:\n"
                f"{feedback}\n"
                f"Please fix these issues in your new output. "
                f"Do NOT repeat the same mistakes."
            )
            state["validation_feedback"] = ""
            logger.info("Injected validation feedback into generation prompt")

        if not state.get("generation_prompt"):
            logger.warning("generation_prompt is empty — rebuilding")
            seed_data = get_seed_data()
            state["generation_prompt"] = build_generation_prompt(
                config={
                    "domain_name": state["domain_name"],
                    "domain_description": state["domain_description"],
                    "text_format": state["text_format"],
                    "text_format_description": state["text_format_description"],
                    "language_name": state["language_name"],
                    "language": state["language"],
                    "region": state["region"],
                    "script": state["script"],
                    "generation_mode": state["generation_mode"],
                    "multi_turn": state["multi_turn"],
                    "num_turns": state["num_turns"],
                },
                entity_spec=state.get("entity_spec"),
                near_miss_terms=state.get("near_miss_terms"),
                seed_data=seed_data,
            )
        return state


class GenerateTextPostProcessor(NodePostProcessorWithState):
    def apply(self, response: SygraMessage, state: SygraState) -> SygraState:
        """Parse LLM response to extract marked text."""
        content = response.message.content
        if not content:
            state["marked_text"] = ""
            logger.warning("LLM returned empty response")
            return state

        # Extract the TEXT: section if present
        marked_text = _extract_text_section(content)
        state["marked_text"] = marked_text

        # For entity_first/ambiguous: also extract generated entity values
        if state.get("generation_mode") in ("entity_first", "ambiguous"):
            entity_values = _extract_entity_values(content)
            state["generated_entity_values"] = entity_values

        logger.info(
            f"LLM generated text: {len(marked_text)} chars, "
            f"markers: {len(MARKER_PATTERN.findall(marked_text))}"
        )
        return state


def _extract_text_section(content: str) -> str:
    """Extract the TEXT: section from LLM output."""
    # Try to find "TEXT:" section
    text_match = re.search(r"TEXT:\s*\n(.*)", content, re.DOTALL)
    if text_match:
        return text_match.group(1).strip()

    # Fallback: if content contains markers, extract lines from the first marker onward
    if "<<" in content and ">>" in content:
        lines = content.split("\n")
        first_marker_idx = next(
            (i for i, line in enumerate(lines) if "<<" in line and ">>" in line),
            None,
        )
        if first_marker_idx is not None:
            return "\n".join(lines[first_marker_idx:]).strip()

    # For negative mode or direct output: return the full content
    return content.strip()


def _extract_entity_values(content: str) -> list[dict]:
    """Extract entity values from the ENTITIES: section."""
    values = []
    entities_match = re.search(r"ENTITIES:\s*\n(.*?)(?:TEXT:|$)", content, re.DOTALL)
    if not entities_match:
        return values

    entity_section = entities_match.group(1)
    # Parse lines like: "1. [PERSON] John Smith"
    pattern = re.compile(r"\d+\.\s*\[([A-Z_]+)\]\s*(.+)")
    for line in entity_section.split("\n"):
        match = pattern.match(line.strip())
        if match:
            values.append({"type": match.group(1), "value": match.group(2).strip()})

    return values


# ---------------------------------------------------------------------------
# S6: Quality Gate 1 (Lambda)
# ---------------------------------------------------------------------------
class QualityGate1(LambdaFunction):
    @staticmethod
    def apply(lambda_node_dict: dict, state: SygraState) -> SygraState:
        """Validate marked text — set qg1_status to 'passed', 'retry', or 'discard'."""
        seed_data = get_seed_data()
        marked_text = state.get("marked_text", "")
        generation_mode = state.get("generation_mode", "entity_first")
        entity_spec = state.get("entity_spec")
        script = state.get("script", "Latin")
        text_format = state.get("text_format", "email")
        retry_count = state.get("qg1_retry_count", 0)

        if not marked_text:
            if retry_count < MAX_QG1_RETRIES:
                state["qg1_status"] = "retry"
                state["qg1_retry_count"] = retry_count + 1
                logger.warning(f"QG1: empty text, retry {retry_count + 1}/{MAX_QG1_RETRIES}")
            else:
                state["qg1_status"] = "discard"
                logger.warning("QG1: empty text after max retries, discarding")
            return state

        language_code = state.get("language", "en")

        passed, reason, validated_text = validate_quality_gate_1(
            marked_text=marked_text,
            entity_spec=entity_spec,
            generation_mode=generation_mode,
            language_script=script,
            language_code=language_code,
            text_format=text_format,
            seed_data=seed_data,
        )

        if passed:
            state["qg1_status"] = "passed"
            state["validated_marked_text"] = validated_text
            logger.info("QG1: PASSED")
        elif retry_count < MAX_QG1_RETRIES:
            state["qg1_status"] = "retry"
            state["qg1_retry_count"] = retry_count + 1
            logger.warning(
                f"QG1: FAILED ({reason}), retry {retry_count + 1}/{MAX_QG1_RETRIES}"
            )
        else:
            state["qg1_status"] = "discard"
            logger.warning(f"QG1: FAILED ({reason}) after max retries, discarding")

        return state


class QualityGate1Router(EdgeCondition):
    @staticmethod
    def apply(state: SygraState) -> str:
        """Route based on QG1 result."""
        status = state.get("qg1_status", "discard")
        if status == "passed":
            return "passed"
        elif status == "retry":
            return "retry"
        else:
            return "discard"


# ---------------------------------------------------------------------------
# S6b: LLM Semantic Validation — Pre/Post Processors + Router
# ---------------------------------------------------------------------------
class LLMValidationPreProcessor(NodePreProcessor):
    def apply(self, state: SygraState) -> SygraState:
        """Build validation prompt from current state and set it for the LLM node."""
        seed_data = get_seed_data()
        validated_text = state.get("validated_marked_text", state.get("marked_text", ""))
        state["validation_prompt"] = build_validation_prompt(
            validated_text=validated_text,
            generation_mode=state.get("generation_mode", "entity_first"),
            entity_spec=state.get("entity_spec"),
            language_name=state.get("language_name", "English"),
            domain_name=state.get("domain_name", "general"),
            text_format=state.get("text_format", "email"),
            supported_entity_types=seed_data.get("entity_types"),
        )
        return state


class LLMValidationPostProcessor(NodePostProcessorWithState):
    def apply(self, response: SygraMessage, state: SygraState) -> SygraState:
        """Parse LLM validation response (JSON pass/fail)."""
        content = response.message.content if response.message else ""
        retry_count = state.get("qg1_retry_count", 0)

        if not content:
            logger.warning("LLM validation returned empty response")
            state["llm_validation_status"] = "retry" if retry_count < MAX_QG1_RETRIES else "discard"
            state["qg1_retry_count"] = retry_count + 1
            return state

        # Parse JSON from the LLM response
        verdict = _parse_validation_json(content)

        if verdict is None:
            # Could not parse — treat as pass (fall back to heuristic checks which already passed)
            logger.warning(f"LLM validation: could not parse JSON, falling through")
            state["llm_validation_status"] = "passed"
            return state

        if verdict.get("pass", False):
            state["llm_validation_status"] = "passed"
            state["validation_feedback"] = ""
            logger.info("LLM validation: PASSED")
        else:
            issues = verdict.get("issues", [])
            issues_str = "; ".join(issues[:3]) if issues else "unspecified"
            if retry_count < MAX_QG1_RETRIES:
                state["llm_validation_status"] = "retry"
                state["qg1_retry_count"] = retry_count + 1
                # Store feedback for the generator to use on retry
                state["validation_feedback"] = issues_str
                logger.warning(
                    f"LLM validation: FAILED ({issues_str}), "
                    f"retry {retry_count + 1}/{MAX_QG1_RETRIES}"
                )
            else:
                state["llm_validation_status"] = "discard"
                state["validation_feedback"] = ""
                logger.warning(
                    f"LLM validation: FAILED ({issues_str}) after max retries, discarding"
                )

        return state


def _parse_validation_json(content: str) -> Optional[dict]:
    """Extract and parse JSON from LLM validation response."""
    # Try direct parse
    try:
        return json.loads(content.strip())
    except json.JSONDecodeError:
        pass

    # Try to find JSON in code block
    json_match = re.search(r"```(?:json)?\s*\n?(\{.*?\})\s*```", content, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except json.JSONDecodeError:
            pass

    # Try to find any JSON object in the content
    json_match = re.search(r"(\{[^{}]*\})", content, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except json.JSONDecodeError:
            pass

    return None


class LLMValidationRouter(EdgeCondition):
    @staticmethod
    def apply(state: SygraState) -> str:
        """Route based on LLM validation result."""
        status = state.get("llm_validation_status", "discard")
        if status == "passed":
            return "passed"
        elif status == "retry":
            return "retry"
        else:
            return "discard"


# ---------------------------------------------------------------------------
# S7: Noise Injection (Lambda)
# ---------------------------------------------------------------------------
class InjectNoise(LambdaFunction):
    @staticmethod
    def apply(lambda_node_dict: dict, state: SygraState) -> SygraState:
        """Apply noise transforms to entity values in markers."""
        seed_data = get_seed_data()
        validated_text = state.get("validated_marked_text", state.get("marked_text", ""))
        script = state.get("script", "Latin")
        generation_mode = state.get("generation_mode", "entity_first")

        # No noise for negative mode (no markers)
        if generation_mode == "negative":
            state["noisy_marked_text"] = validated_text
            state["noise_log"] = []
            return state

        noisy_text, noise_log = inject_noise(
            marked_text=validated_text,
            language_script=script,
            noise_transforms=seed_data["noise_transforms"],
        )

        state["noisy_marked_text"] = noisy_text
        state["noise_log"] = noise_log

        if noise_log:
            logger.info(f"S7: Applied {len(noise_log)} noise transform(s)")
        else:
            logger.info("S7: No noise applied")

        return state


# ---------------------------------------------------------------------------
# S8: Span Extraction (Lambda)
# ---------------------------------------------------------------------------
class ExtractSpans(LambdaFunction):
    @staticmethod
    def apply(lambda_node_dict: dict, state: SygraState) -> SygraState:
        """Strip markers, compute character spans."""
        noisy_text = state.get("noisy_marked_text", "")
        language = state.get("language", "en")
        script = state.get("script", "Latin")
        generation_mode = state.get("generation_mode", "entity_first")

        # Negative mode: no markers, no spans
        if generation_mode == "negative":
            state["clean_text"] = noisy_text
            state["spans"] = []
            state["span_extraction_status"] = "passed"
            return state

        clean_text, spans, success = extract_spans(
            marked_text=noisy_text,
            language=language,
            language_script=script,
        )

        state["clean_text"] = clean_text
        state["spans"] = spans

        if success:
            state["span_extraction_status"] = "passed"
            logger.info(f"S8: Extracted {len(spans)} spans from {len(clean_text)} chars")
        else:
            state["span_extraction_status"] = "discard"
            logger.warning("S8: Span validation failed, discarding")

        return state


class SpanExtractionRouter(EdgeCondition):
    @staticmethod
    def apply(state: SygraState) -> str:
        """Route based on span extraction result."""
        status = state.get("span_extraction_status", "discard")
        if status == "passed":
            return "passed"
        return "discard"


# ---------------------------------------------------------------------------
# S9: Quality Gate 2 + Final Assembly (Lambda)
# ---------------------------------------------------------------------------
class FinalAssembly(LambdaFunction):
    @staticmethod
    def apply(lambda_node_dict: dict, state: SygraState) -> SygraState:
        """Final validation, deduplication, and output assembly."""
        global _seen_hashes

        clean_text = state.get("clean_text", "")
        spans = state.get("spans", [])
        entity_spec = state.get("entity_spec")
        generation_mode = state.get("generation_mode", "entity_first")
        noise_log = state.get("noise_log", [])

        # QG2 validation
        with _seen_hashes_lock:
            passed, reason = validate_quality_gate_2(
                clean_text=clean_text,
                spans=spans,
                entity_spec=entity_spec,
                generation_mode=generation_mode,
                seen_hashes=_seen_hashes,
            )

        if not passed:
            logger.warning(f"S9 QG2: FAILED ({reason}), discarding")
            state["final_text"] = None
            state["final_entities"] = None
            state["final_metadata"] = None
            state["sample_id"] = None
            return state

        # Generate sample ID
        sample_id = _next_sample_id()

        # Build per-type pattern ID queues from entity_spec
        patterns_used = []
        pattern_queues: dict[str, list] = {}
        if entity_spec:
            for entry in entity_spec:
                pats = entry.get("patterns", [])
                patterns_used.extend(pats)
                etype = entry["type"]
                if etype not in pattern_queues:
                    pattern_queues[etype] = []
                pattern_queues[etype].extend(pats)

        # Assemble final output — assign pattern_id per entity
        sorted_spans = sorted(spans, key=lambda x: x["start"])
        final_entities = []
        for s in sorted_spans:
            etype = s["type"]
            queue = pattern_queues.get(etype, [])
            pid = queue.pop(0) if queue else None
            entity = {
                "start": s["start"],
                "end": s["end"],
                "type": etype,
                "text": s["text"],
                "pattern_id": pid,
            }
            final_entities.append(entity)

        state["sample_id"] = sample_id
        state["final_text"] = clean_text
        state["final_entities"] = final_entities
        state["final_metadata"] = {
            "domain": state.get("domain"),
            "text_format": state.get("text_format"),
            "language": state.get("language"),
            "region": state.get("region"),
            "generation_mode": generation_mode,
            "patterns_used": patterns_used,
            "noise_applied": len(noise_log) > 0,
            "noise_log": noise_log,
            "multi_turn": state.get("multi_turn", False),
            "num_turns": state.get("num_turns"),
            "has_ambiguous_entities": generation_mode == "ambiguous",
        }

        logger.info(
            f"S9: Assembled sample {sample_id}: "
            f"{len(clean_text)} chars, {len(spans)} entities"
        )
        return state


# ---------------------------------------------------------------------------
# Output Generator
# ---------------------------------------------------------------------------
class NEROutputGenerator(BaseOutputGenerator):
    def generate(self, state: SygraState) -> Optional[dict[str, Any]]:
        """Skip discarded records by returning None (framework filters them out)."""
        # If the pipeline discarded this sample, final_text will be None
        if state.get("final_text") is None:
            logger.info("Skipping discarded record from output")
            return None
        return self._build_record(state)

    @staticmethod
    def build_entities(data: Any, state: SygraState) -> list[dict]:
        """Transform entities for output."""
        if data is None:
            return []
        return data

    @staticmethod
    def build_metadata(data: Any, state: SygraState) -> dict:
        """Transform metadata for output."""
        if data is None:
            return {}
        return data
