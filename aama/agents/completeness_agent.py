"""
Completeness Agent for AAMA (Atomic Accreditation Monitor Assistant)
Checks if reports contain all required sections and information
"""

from typing import Dict, List, Any
from ..core.llm_orchestrator import LLMOrchestrator
from ..models.database import Report

class CompletenessAgent:
    def __init__(self, llm_orchestrator: LLMOrchestrator):
        self.llm_orchestrator = llm_orchestrator

    def check_completeness(self, report: Report, required_sections: List[str] = None) -> Dict[str, Any]:
        """
        Check if a report contains all required sections
        """
        if required_sections is None:
            # Define standard required sections for different report types
            required_sections = self._get_standard_sections(report.type)
        
        # Extract report content
        report_content = self._extract_report_content(report)
        
        # Perform completeness check
        completeness_result = self.llm_orchestrator.check_completeness(
            report_content=report_content,
            required_sections=required_sections
        )
        
        return {
            "report_id": report.id,
            "completeness_score": self._calculate_completeness_score(completeness_result, required_sections),
            "sections_present": self._extract_present_sections(completeness_result),
            "sections_missing": self._extract_missing_sections(completeness_result, required_sections),
            "quality_assessment": self._extract_quality_assessment(completeness_result),
            "recommendations": self._extract_recommendations(completeness_result)
        }

    def _get_standard_sections(self, report_type: str) -> List[str]:
        """
        Get standard required sections based on report type
        """
        standard_sections = {
            "monthly": [
                "Executive Summary",
                "Operational Overview",
                "Safety Indicators",
                "Compliance Status",
                "Incidents Report",
                "Corrective Actions",
                "Next Month Plan"
            ],
            "quarterly": [
                "Executive Summary",
                "Quarter Overview",
                "Performance Metrics",
                "Safety Assessment",
                "Compliance Review",
                "Audit Findings",
                "Trend Analysis",
                "Improvement Initiatives",
                "Next Quarter Objectives"
            ],
            "annual": [
                "Executive Summary",
                "Annual Performance Review",
                "Safety Statistics",
                "Regulatory Compliance",
                "Major Incidents Analysis",
                "Financial Impact",
                "Stakeholder Communications",
                "Strategic Goals",
                "Risk Assessment",
                "Future Outlook"
            ],
            "extraordinary": [
                "Event Description",
                "Immediate Response",
                "Impact Assessment",
                "Corrective Measures",
                "Preventive Actions",
                "Timeline",
                "Responsibility Assignment"
            ],
            "incident": [
                "Incident Details",
                "Root Cause Analysis",
                "Safety Implications",
                "Response Actions",
                "Lessons Learned",
                "Prevention Measures",
                "Affected Systems",
                "Personnel Involved"
            ]
        }
        
        return standard_sections.get(report_type, [
            "Executive Summary",
            "Main Content",
            "Conclusions",
            "Recommendations"
        ])

    def _extract_report_content(self, report: Report) -> str:
        """
        Extract content from a report for completeness check
        """
        # This would involve reading the file at report.file_path
        # and extracting text content depending on file type
        # For now, we'll simulate this with the report's metadata and title
        content_parts = [
            f"Title: {report.title}",
            f"Type: {report.type}",
            f"Content Preview: {str(report.metadata_info)[:500] if report.metadata_info else 'No metadata'}",
            f"Analysis Results: {str(report.analysis_results)[:500] if report.analysis_results else 'No analysis'}"
        ]
        
        # In a real implementation, we would read the actual file content
        # based on the file type (PDF, DOCX, etc.)
        return "\n".join(content_parts)

    def _calculate_completeness_score(self, completeness_result: Dict[str, Any], required_sections: List[str]) -> float:
        """
        Calculate a completeness score based on the number of present sections
        """
        if not completeness_result.get('parsed_successfully', True):
            # If parsing failed, return a low score
            return 0.3  # Default low score when parsing fails
        
        # Count how many required sections are present
        sections_present = self._extract_present_sections(completeness_result)
        total_required = len(required_sections)
        present_count = sum(1 for section in required_sections if any(sec.lower() in section.lower() for sec in sections_present))
        
        if total_required == 0:
            return 1.0  # If no sections required, it's 100% complete
        
        return present_count / total_required

    def _extract_present_sections(self, completeness_result: Dict[str, Any]) -> List[str]:
        """
        Extract the list of present sections from the completeness check result
        """
        present_sections = []
        
        if completeness_result.get('parsed_successfully', False):
            # Look for present sections in the structured result
            if "completeness_check" in completeness_result:
                check_data = completeness_result["completeness_check"]
                if isinstance(check_data, dict):
                    # Try different possible keys for present sections
                    for key in ["present_sections", "sections_present", "found_sections"]:
                        if key in check_data:
                            sections = check_data[key]
                            if isinstance(sections, list):
                                present_sections.extend(sections)
                            elif isinstance(sections, str):
                                present_sections.append(sections)
        
        return present_sections

    def _extract_missing_sections(self, completeness_result: Dict[str, Any], required_sections: List[str]) -> List[str]:
        """
        Extract the list of missing sections by comparing required vs present
        """
        present_sections = [sec.lower() for sec in self._extract_present_sections(completeness_result)]
        missing_sections = []
        
        for req_section in required_sections:
            # Check if any of the present sections contain this required section
            found = False
            for pres_section in present_sections:
                if req_section.lower() in pres_section or pres_section in req_section.lower():
                    found = True
                    break
            
            if not found:
                missing_sections.append(req_section)
        
        return missing_sections

    def _extract_quality_assessment(self, completeness_result: Dict[str, Any]) -> Dict[str, str]:
        """
        Extract quality assessment for each section
        """
        quality_assessment = {}
        
        if completeness_result.get('parsed_successfully', False):
            if "completeness_check" in completeness_result:
                check_data = completeness_result["completeness_check"]
                if isinstance(check_data, dict) and "quality_assessment" in check_data:
                    quality_assessment = check_data["quality_assessment"]
        
        return quality_assessment

    def _extract_recommendations(self, completeness_result: Dict[str, Any]) -> List[str]:
        """
        Extract recommendations from the completeness check result
        """
        recommendations = []
        
        if completeness_result.get('parsed_successfully', False):
            if "completeness_check" in completeness_result:
                check_data = completeness_result["completeness_check"]
                if isinstance(check_data, dict) and "recommendations" in check_data:
                    recs = check_data["recommendations"]
                    if isinstance(recs, list):
                        recommendations.extend(recs)
                    elif isinstance(recs, str):
                        recommendations.append(recs)
        
        return recommendations

    def check_completeness_batch(
        self, 
        reports: List[Report], 
        required_sections_map: Dict[str, List[str]] = None
    ) -> List[Dict[str, Any]]:
        """
        Check completeness for multiple reports
        """
        results = []
        
        for report in reports:
            required_sections = None
            if required_sections_map:
                required_sections = required_sections_map.get(report.type)
            
            result = self.check_completeness(report, required_sections)
            results.append(result)
        
        return results