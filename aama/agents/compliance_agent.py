"""
Compliance Agent for AAMA (Atomic Accreditation Monitor Assistant)
Implements the compliance checking functionality using Agentic RAG
"""

from typing import Dict, List, Any
from ..core.llm_orchestrator import LLMOrchestrator
from ..models.database import Report, AccreditedPerson

class ComplianceAgent:
    def __init__(self, llm_orchestrator: LLMOrchestrator):
        self.llm_orchestrator = llm_orchestrator

    def check_compliance(self, report: Report, normative_documents: List[str]) -> Dict[str, Any]:
        """
        Check if a report complies with normative documents
        """
        # Extract report content
        report_content = self._extract_report_content(report)
        
        # Perform compliance analysis
        analysis_result = self.llm_orchestrator.analyze_compliance(
            report_content=report_content,
            normative_docs=normative_documents
        )
        
        return {
            "report_id": report.id,
            "compliance_status": self._determine_compliance_status(analysis_result),
            "detailed_analysis": analysis_result,
            "recommendations": self._extract_recommendations(analysis_result)
        }

    def _extract_report_content(self, report: Report) -> str:
        """
        Extract content from a report for analysis
        """
        # This would involve reading the file at report.file_path
        # and extracting text content depending on file type
        # For now, we'll simulate this with the report's metadata and title
        content_parts = [
            f"Title: {report.title}",
            f"Type: {report.type}",
            f"Metadata: {report.metadata_info}"
        ]
        
        # In a real implementation, we would read the actual file content
        # based on the file type (PDF, DOCX, etc.)
        return "\n".join(content_parts)

    def _determine_compliance_status(self, analysis_result: Dict[str, Any]) -> str:
        """
        Determine overall compliance status from analysis result
        """
        if not analysis_result.get('parsed_successfully', True):
            return "unknown"
        
        # Look for specific indicators in the analysis
        analysis_text = str(analysis_result)
        
        if "not met" in analysis_text.lower() or "requirement not met" in analysis_text.lower():
            return "non_compliant"
        elif "met" in analysis_text.lower() and "not met" not in analysis_text.lower():
            return "compliant"
        else:
            return "requires_review"

    def _extract_recommendations(self, analysis_result: Dict[str, Any]) -> List[str]:
        """
        Extract recommendations from analysis result
        """
        recommendations = []
        
        if isinstance(analysis_result, dict):
            # Extract recommendations if they're in the structured result
            if "recommendations" in analysis_result:
                recs = analysis_result["recommendations"]
                if isinstance(recs, list):
                    recommendations.extend(recs)
                elif isinstance(recs, str):
                    recommendations.append(recs)
        
        return recommendations

    def check_multiple_reports_compliance(
        self, 
        reports: List[Report], 
        normative_documents: List[str]
    ) -> List[Dict[str, Any]]:
        """
        Check compliance for multiple reports
        """
        results = []
        for report in reports:
            result = self.check_compliance(report, normative_documents)
            results.append(result)
        
        return results