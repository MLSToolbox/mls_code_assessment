"""
Tests for Settings.VALID_ANALYZERS, which used to be a hand-maintained set
that had to be kept in sync with AnalyzerFactory by hand in two places. It's
now derived directly from the factory, so these are really regression tests
against that duplication coming back.
"""
from analyzers.factory import AnalyzerFactory
from config.settings import settings


def test_valid_analyzers_matches_the_factory_exactly():
    assert settings.VALID_ANALYZERS == set(AnalyzerFactory.get_available_analyzers())


def test_valid_analyzers_is_a_set_of_strings():
    assert isinstance(settings.VALID_ANALYZERS, set)
    assert all(isinstance(name, str) for name in settings.VALID_ANALYZERS)
    assert len(settings.VALID_ANALYZERS) > 0


def test_registering_a_new_analyzer_shows_up_in_valid_analyzers():
    """
    AnalyzerFactory.register_analyzer() is the documented extension point
    for plugins/new analyzers. Confirms VALID_ANALYZERS reflects it without
    needing a second, separate registration step.
    """
    from analyzers.base_analyzer import BaseAnalyzer

    class _DummyAnalyzer(BaseAnalyzer):
        @property
        def analyzer_id(self):
            return "dummy_test_analyzer"

        def analyze(self):
            raise NotImplementedError

    try:
        AnalyzerFactory.register_analyzer("dummy_test_analyzer", _DummyAnalyzer)
        assert "dummy_test_analyzer" in settings.VALID_ANALYZERS
    finally:
        # Don't leak this into other tests.
        AnalyzerFactory._analyzers.pop("dummy_test_analyzer", None)
