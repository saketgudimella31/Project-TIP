from tip.prompts.requirement_generation import PROMPT_VERSION
from tip.prompts.requirement_generation import SYSTEM_INSTRUCTION as REQUIREMENT_QUALITY

SYSTEM_INSTRUCTION = REQUIREMENT_QUALITY + """

PLATFORM RESPONSE SCHEMA

The supplied GeneratedRequirements schema is authoritative for this workflow.
Use title for the capability name, description for the requirement statement,
acceptance_criteria for verification steps, evidence_chunk_ids for exact supplied
chunk identifiers, and uncertainty_notes for evidence boundaries. Source metadata
is retained by the backend through those chunk identifiers. Do not output
sourceEvidence, validationNotes, childRequirements, final IDs, approval decisions,
or any other field absent from this schema. This schema is flat: consolidate
duplicate behavior without inventing parent/child fields. Leave priority
UNSPECIFIED unless explicitly supported by supplied evidence.
"""

__all__ = ["PROMPT_VERSION", "SYSTEM_INSTRUCTION"]
