"""
Business logic services.

Avoid importing every service eagerly at package import time. Importing one
service such as ``app.services.sms_service`` should not pull the entire service
layer and all of its heavy dependencies into memory.
"""

from importlib import import_module

_EXPORTS = {
    "MegafonSMSService": ("app.services.sms_service", "MegafonSMSService"),
    "sms_service": ("app.services.sms_service", "sms_service"),
    "AuthService": ("app.services.auth_service", "AuthService"),
    "AuditService": ("app.services.audit_service", "AuditService"),
    "ImportService": ("app.services.import_service", "ImportService"),
    "StorageService": ("app.services.storage_service", "StorageService"),
    "storage_service": ("app.services.storage_service", "storage_service"),
    "CourseService": ("app.services.course_service", "CourseService"),
    "ContentService": ("app.services.content_service", "ContentService"),
    "CourseBuilderService": ("app.services.course_builder_service", "CourseBuilderService"),
    "LearningPathService": ("app.services.learning_path_service", "LearningPathService"),
    "EnrollmentService": ("app.services.learning_path_service", "EnrollmentService"),
    "ProgressService": ("app.services.learning_path_service", "ProgressService"),
    "QuestionService": ("app.services.quiz_service", "QuestionService"),
    "QuizService": ("app.services.quiz_service", "QuizService"),
    "SurveyService": ("app.services.quiz_service", "SurveyService"),
    "AssignmentService": ("app.services.quiz_service", "AssignmentService"),
    "CertificateService": ("app.services.certificate_service", "CertificateService"),
    "AnalyticsService": ("app.services.analytics_service", "AnalyticsService"),
    "ReportService": ("app.services.analytics_service", "ReportService"),
}

__all__ = list(_EXPORTS)


def __getattr__(name: str):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    module_name, attr_name = _EXPORTS[name]
    value = getattr(import_module(module_name), attr_name)
    globals()[name] = value
    return value
