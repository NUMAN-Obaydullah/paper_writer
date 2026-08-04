from pydantic import BaseModel, Field
from typing import List

class CSMethodologyExtraction(BaseModel):
    architectural_innovations: List[str] = Field(
        description="Core modifications made to existing architectures (e.g., 'Replaced standard cross-attention with linear attention', 'Introduced a novel loss function for edge detection')."
    )
    computational_bottlenecks: List[str] = Field(
        description="Explicitly stated hardware or efficiency limitations (e.g., 'Requires 4x A100 GPUs for training', 'Inference time degrades exponentially with sequence length')."
    )
    dataset_and_biases: List[str] = Field(
        description="Details about the datasets used and any noted domain shifts, adversarial vulnerabilities, or lack of generalization."
    )
    unresolved_future_work: List[str] = Field(
        description="Specific problems the authors explicitly leave for future research."
    )
