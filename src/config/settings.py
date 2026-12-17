import os
from typing import Set


class Settings:
    # Server settings
    HOST: str = os.getenv('HOST', '0.0.0.0')
    PORT: int = int(os.getenv('PORT', '5060'))
    DEBUG: bool = os.getenv('DEBUG', 'False').lower() == 'true'

    # API settings
    API_PREFIX: str = '/api'

    @property
    def VALID_ANALYZERS(self) -> Set[str]:
        """
        Valid analyzer type names, derived from AnalyzerFactory itself so
        this can never drift out of sync with the actual registered
        analyzers (it previously had to be kept in sync by hand in two
        places, and it was easy to forget one when adding/removing an
        analyzer).

        Imported locally, not at module level, to avoid a circular import:
        analyzer modules (e.g. pylint_analyzer.py) import `settings` from
        this same module, so AnalyzerFactory can't be imported until this
        module has finished loading.
        """
        from analyzers.factory import AnalyzerFactory
        return set(AnalyzerFactory.get_available_analyzers())

    # Session settings
    SESSION_BASE_PATH: str = os.getenv('SESSION_BASE_PATH', '/tmp/mls_sessions')
    SESSION_TTL_MINUTES: int = int(os.getenv('SESSION_TTL_MINUTES') or '60')

    # Upload limits (untrusted input hardening)
    # Compressed upload size accepted by Flask itself (413 before our code even runs).
    MAX_UPLOAD_SIZE_BYTES: int = int(os.getenv('MAX_UPLOAD_SIZE_BYTES') or str(50 * 1024 * 1024))
    # Total uncompressed size allowed when extracting a ZIP - guards against zip bombs
    # (a small compressed file that expands to gigabytes on disk).
    MAX_ZIP_UNCOMPRESSED_SIZE_BYTES: int = int(
        os.getenv('MAX_ZIP_UNCOMPRESSED_SIZE_BYTES') or str(500 * 1024 * 1024)
    )
    
    # Cleanup scheduler settings
    CLEANUP_INTERVAL_MINUTES: int = int(os.getenv('CLEANUP_INTERVAL_MINUTES') or '30')
    
    # CORS settings
    CORS_ORIGINS: str = os.getenv('CORS_ORIGINS', '*')
    
    # Analyzer configurations
    ANALYZER_CONFIG = {
        "pylint": {
            "output_format": "json2",
            "disable": [
                "E0401",  # import-error (common in isolated environments)
                "C0114",  # missing-module-docstring
                "C0115",  # missing-class-docstring
                "C0116"   # missing-function-docstring
            ]
        },
        "radon_cc": {
            "min": "A",
            "max": "F",
            "show_complexity": True
        },
        "radon_mi": {
            "min": "A",
            "max": "C",
            "show_complexity": True
        },
        "ccpm": {
            # Minimum number of lines of code for a file to be considered
            # in cohesion evaluation. Files below this threshold will be
            # analyzed but marked as "too_small" if they show low cohesion.
            "nloc_threshold": 30
        }
    }


# Global settings instance
settings = Settings()
