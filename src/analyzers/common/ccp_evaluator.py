"""
Shared rule-matching base for CCP_i (conceptual cohesion) evaluators.

CCPM and CCPP both evaluate rules keyed on the same three binary
indicators produced by analyzers.common.ccp_calculator.calculate_ccp()
(mp, ms, mpc). This is the single source of truth for that matching
logic, so module- and package-level evaluators can never diverge from
each other - mirroring the same discipline already applied to the CCP_i
score calculation itself.
"""

from typing import Dict, Optional

from analyzers.base_evaluator import BaseEvaluator


class CCPEvaluatorBase(BaseEvaluator):
    """
    Base evaluator for CCP_i-style rules (CCPM, CCPP).

    Matches rules against the paper's binary indicators (mp, ms, mpc) as
    already computed by analyzers.common.ccp_calculator.calculate_ccp().
    Components with no CCP_i level (mp/ms/mpc are None - non_ml_file or
    non_ml_package) never match any rule, which is intentional: there's
    nothing to diagnose for a component without pipeline evidence.
    """

    def _match_rule(self, metrics: Dict) -> Optional[Dict]:
        mp = metrics.get('mp')
        ms = metrics.get('ms')
        mpc = metrics.get('mpc')

        if mp is None or ms is None or mpc is None:
            return None

        for rule in self.rules:
            conditions = rule['conditions']
            if conditions['mp'] != mp:
                continue
            if conditions['ms'] != ms:
                continue
            if conditions['mpc'] != mpc:
                continue
            return rule

        return None
