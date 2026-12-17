import logging
import time
from typing import Dict, Any, Tuple, Union
from datetime import datetime, timezone
from werkzeug.datastructures import FileStorage
from session.session_manager import SessionManager
from session.session_storage import SessionStorage
from analyzers.factory import AnalyzerFactory
from core.tree_generator import TreeGenerator
from core.analysis_context import AnalysisContext
from analyzers.pipeline.pipeline_overrides import AnalysisRequest
from core.analysis_result import AnalysisResult
from core.exceptions import SessionNotFoundError, ValidationError
from metrics import get_metric_metadata
import config.settings as config

logger = logging.getLogger(__name__)


class UploadService:
    """Handles ZIP upload and initial pipeline detection."""
    
    @staticmethod
    def process_upload(upload_data: Tuple[str, Union[bytes, str]]) -> Dict[str, Any]:
        """
        Process uploaded file (ZIP or Git URL) and create session.
        
        Args:
            upload_data: Tuple of (source_type, content) where:
                - source_type is "zip" or "git"
                - content is bytes for ZIP or string URL for Git
            
        Returns:
            Dictionary with session_id, tree_structure, and auto_detected_pipeline
            
        Raises:
            SessionError: If session creation fails
            Exception: For other processing errors
        """
        source_type, content = upload_data
        start_time = time.time()

        # Create session with appropriate source
        if source_type == "zip":
            session = SessionManager(
                app_zip=content,
                base_path=config.settings.SESSION_BASE_PATH
            )
        elif source_type == "git":
            session = SessionManager(
                git_url=content,
                base_path=config.settings.SESSION_BASE_PATH
            )
        else:
            raise ValueError(f"Unknown source type: {source_type}")
        
        session.ensure_setup()
        
        # Generate tree structure
        tree_generator = TreeGenerator(session.local_path)
        tree_structure = tree_generator.generate()
        
        # Auto-detect pipeline
        pipeline_analyzer = AnalyzerFactory.create_analyzer(
            "pipeline", session.session_id, session.local_path
        )
        pipeline_result = pipeline_analyzer.analyze()

        # Detect non-ML content (GUI/web framework keywords and imports) per file,
        # so the client can flag files that mix ML code with other concerns before
        # the user runs the full analysis. This reuses MLContentAnalyzer's own
        # detection logic/config rather than duplicating the keyword list here.
        ml_content_analyzer = AnalyzerFactory.create_analyzer(
            "ml_content", session.session_id, session.local_path
        )
        non_ml_keywords_found = {}
        for py_file in ml_content_analyzer.context.get_all_python_files():
            file_result = ml_content_analyzer.analyze_file(py_file)
            if file_result["non_ml_keywords_found"]:
                non_ml_keywords_found[py_file] = file_result["non_ml_keywords_found"]
        pipeline_result.details["non_ml_keywords_found"] = non_ml_keywords_found

        # Save session metadata
        session.save_session(
            tree_structure=tree_structure,
            auto_detected_pipeline=pipeline_result.details,
            ttl_minutes=config.settings.SESSION_TTL_MINUTES
        )

        logger.info(
            "Upload processed: session=%s source=%s duration=%.2fs",
            session.session_id, source_type, time.time() - start_time,
            extra={
                'session_id': session.session_id,
                'source_type': source_type,
                'duration_s': round(time.time() - start_time, 2),
                'files_analyzed': pipeline_result.details.get('files_analyzed'),
            }
        )

        return {
            "session_id": session.session_id,
            "tree_structure": tree_structure,
            "auto_detected_pipeline": pipeline_result.details
        }


class AnalysisService:
    """Handles code analysis for existing sessions."""
    
    @staticmethod
    def analyze_session(session_id: str, analysis_request: AnalysisRequest) -> Dict[str, Any]:
        """
        Perform analysis on an existing session.
        
        Args:
            session_id: ID of the session to analyze
            analysis_request: Analysis configuration and overrides
            
        Returns:
            Dictionary with analysis results and metadata
            
        Raises:
            SessionNotFoundError: If session not found or expired
            SessionError: If session invalid
            AnalyzerError: For analysis errors
        """
        start_time = time.time()
        logger.info(
            "Analysis requested: session=%s analyzers=%s",
            session_id, analysis_request.analyzers,
            extra={'session_id': session_id, 'analyzers': analysis_request.analyzers}
        )

        # Validate session exists
        if not SessionStorage.exists(session_id, config.settings.SESSION_BASE_PATH):
            raise SessionNotFoundError(session_id)

        # Load session
        session = SessionManager.load_session(
            session_id, 
            base_path=config.settings.SESSION_BASE_PATH
        )
        
        # Get pipeline metadata
        metadata = session.get_metadata()
        pipeline_metadata = metadata.get("auto_detected_pipeline")
        tree_metadata = metadata.get("tree_structure")

        if not isinstance(pipeline_metadata, dict):
            raise ValidationError(
                "Session pipeline metadata is missing or invalid.",
                field="session_id"
            )
        
        has_pipeline_overrides = bool(
            analysis_request.pipeline_overrides and (
                analysis_request.pipeline_overrides.file_stages or
                analysis_request.pipeline_overrides.excluded_files or
                analysis_request.pipeline_overrides.mixed_content_overrides
            )
        )

        # Apply pipeline overrides FIRST if they exist
        # This ensures all analyzers use the updated metadata
        if has_pipeline_overrides:
            logger.info(
                "Applying pipeline overrides for session=%s", session_id,
                extra={'session_id': session_id}
            )
            pipeline_analyzer = AnalyzerFactory.create_analyzer(
                "pipeline", session_id, session.local_path, None
            )
            pipeline_metadata = pipeline_analyzer.apply_overrides(
                auto_detected=pipeline_metadata,
                overrides=analysis_request.pipeline_overrides
            )
        
        # Create shared analysis context with (potentially overridden) pipeline metadata
        shared_context = AnalysisContext(
            session_id,
            session.local_path,
            pipeline_metadata=pipeline_metadata,
            tree_metadata=tree_metadata,
            manual_override_applied=has_pipeline_overrides,
            mixed_content_overrides=(
                analysis_request.pipeline_overrides.mixed_content_overrides
                if analysis_request.pipeline_overrides else None
            )
        )
        pipeline_metadata = shared_context.get_pipeline_metadata() or pipeline_metadata

        scoped_files = shared_context.get_python_files()
        requires_scoped_files = any(
            analyzer_type != "pipeline"
            for analyzer_type in analysis_request.analyzers
        )
        if requires_scoped_files and not scoped_files:
            raise ValidationError(
                "No files with valid pipeline stages were found. Assign at least one stage to one file before running analysis.",
                field="pipeline_overrides.file_stages"
            )
        
        results = {}
        
        # Run all analyzers (including pipeline if requested)
        for analyzer_type in analysis_request.analyzers:
            if analyzer_type == "pipeline":
                # For pipeline, just create the result from the metadata we already have
                results["pipeline"] = AnalysisResult(
                    analyzer_id="pipeline_detection",
                    score=10.0 if pipeline_metadata["is_valid_pipeline"] else 0.0,
                    messages={},
                    module_count=pipeline_metadata.get("files_analyzed", 0),
                    metric_metadata=get_metric_metadata("pipeline_detection"),
                    details=pipeline_metadata
                )
            else:
                analyzer = AnalyzerFactory.create_analyzer(
                    analyzer_type, session_id, session.local_path, shared_context
                )

                result = analyzer.analyze()
                results[analyzer_type] = result
        
        # Serialize results
        serialized_results = {
            key: value.to_dict() if isinstance(value, AnalysisResult) else value
            for key, value in results.items()
        }
        
        # Save results to session
        session.save_analysis_results(serialized_results)

        logger.info(
            "Analysis completed: session=%s duration=%.2fs",
            session_id, time.time() - start_time,
            extra={
                'session_id': session_id,
                'duration_s': round(time.time() - start_time, 2),
                'analyzers': list(results.keys()),
            }
        )

        return {
            "session_id": session_id,
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "results": serialized_results
        }
