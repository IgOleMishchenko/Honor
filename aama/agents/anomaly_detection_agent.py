"""
Anomaly Detection Agent for AAMA (Atomic Accreditation Monitor Assistant)
Implements anomaly detection in reports using Agentic RAG
"""

from typing import Dict, List, Any
from datetime import datetime
from ..core.llm_orchestrator import LLMOrchestrator
from ..models.database import Report, AccreditedPerson

class AnomalyDetectionAgent:
    def __init__(self, llm_orchestrator: LLMOrchestrator):
        self.llm_orchestrator = llm_orchestrator

    def detect_anomalies(self, current_report: Report, historical_reports: List[Report]) -> Dict[str, Any]:
        """
        Detect anomalies in the current report compared to historical reports
        """
        # Prepare current report data
        current_data = self._prepare_report_data(current_report)
        
        # Prepare historical data
        historical_data = [self._prepare_report_data(report) for report in historical_reports]
        
        # Perform anomaly detection
        anomaly_result = self.llm_orchestrator.detect_anomalies(
            report_data=current_data,
            historical_data=historical_data
        )
        
        return {
            "report_id": current_report.id,
            "anomalies_detected": self._count_anomalies(anomaly_result),
            "anomaly_details": anomaly_result,
            "risk_level": self._calculate_risk_level(anomaly_result),
            "action_required": self._determine_action_required(anomaly_result)
        }

    def _prepare_report_data(self, report: Report) -> Dict[str, Any]:
        """
        Prepare report data for anomaly detection
        """
        return {
            "id": report.id,
            "title": report.title,
            "type": report.type,
            "submission_date": report.submission_date.isoformat() if report.submission_date else None,
            "due_date": report.due_date.isoformat() if report.due_date else None,
            "metadata": report.metadata_info,
            "analysis_results": report.analysis_results,
            "is_compliant": report.is_compliant,
            "anomalies_found": report.anomalies_found
        }

    def _count_anomalies(self, anomaly_result: Dict[str, Any]) -> int:
        """
        Count the number of detected anomalies
        """
        if not anomaly_result.get('parsed_successfully', True):
            # If parsing failed, look for anomalies in the raw text
            anomaly_text = str(anomaly_result.get('anomalies', ''))
            return anomaly_text.lower().count('anomaly') + anomaly_text.lower().count('outlier') + anomaly_text.lower().count('deviation')
        
        # If parsing succeeded, count based on structured data
        # This would depend on the structure of the returned JSON
        anomalies = anomaly_result.get('anomalies', [])
        if isinstance(anomalies, list):
            return len(anomalies)
        elif isinstance(anomalies, str):
            # If anomalies are described in text form
            return 1 if anomalies.strip() else 0
        else:
            return 0

    def _calculate_risk_level(self, anomaly_result: Dict[str, Any]) -> str:
        """
        Calculate risk level based on anomalies detected
        """
        anomaly_count = self._count_anomalies(anomaly_result)
        
        if anomaly_count == 0:
            return "low"
        elif anomaly_count <= 2:
            return "medium"
        elif anomaly_count <= 5:
            return "high"
        else:
            return "critical"

    def _determine_action_required(self, anomaly_result: Dict[str, Any]) -> List[str]:
        """
        Determine actions required based on anomalies detected
        """
        actions = []
        
        if not anomaly_result.get('parsed_successfully', True):
            actions.append("Manual review required - AI analysis could not be parsed")
            return actions
        
        # Based on the anomaly details, suggest actions
        anomaly_details = str(anomaly_result)
        
        if "missing" in anomaly_details.lower():
            actions.append("Verify missing information in report")
        
        if "inconsistenc" in anomaly_details.lower() or "contradict" in anomaly_details.lower():
            actions.append("Investigate inconsistencies in reported data")
        
        if "deviation" in anomaly_details.lower() or "outlier" in anomaly_details.lower():
            actions.append("Review outlier values and their impact")
        
        if "deadline" in anomaly_details.lower() or "late" in anomaly_details.lower() or "delay" in anomaly_details.lower():
            actions.append("Follow up on delayed submissions")
        
        if not actions:
            actions.append("No specific action required based on anomaly detection")
        
        return actions

    def detect_anomalies_batch(
        self, 
        reports_to_check: List[Report], 
        historical_data_map: Dict[int, List[Report]]
    ) -> List[Dict[str, Any]]:
        """
        Detect anomalies for multiple reports
        """
        results = []
        
        for report in reports_to_check:
            # Get historical reports for the same accredited person
            historical_reports = historical_data_map.get(report.accredited_person_id, [])
            
            result = self.detect_anomalies(report, historical_reports)
            results.append(result)
        
        return results