import os
from analyzers.common import CCPEvaluatorBase


class CCPMEvaluator(CCPEvaluatorBase):
    """
    Evaluator for CCPM (Conceptual Cohesion of Pipeline Modules) metrics.
    Matches calculated metrics against predefined rules to generate
    diagnosis and recommendations.

    Rule matching (mp/ms/mpc) lives in CCPEvaluatorBase, shared with
    CCPPEvaluator so module- and package-level evaluation never diverge.
    """

    def __init__(self):
        """
        Initialize CCPM evaluator with rules from ccpm_rules.json.
        """
        rules_path = os.path.join(
            os.path.dirname(__file__),
            'ccpm_rules.json'
        )
        super().__init__(rules_path)
