# Generated from qeet_id/_async/resources/operations.py by scripts/unasync.py. Edit that file, not this one.
"""Operations: audit log, analytics, billing, GDPR, email, retention, log sinks, rate limits (operations.yaml)."""

from collections.abc import Mapping
from typing import Literal, Unpack

from qeet_id._options import RequestOptions
from qeet_id._pagination import ListResult, Page
from qeet_id._request import path
from qeet_id._sync._resource import APIResource
from qeet_id._sync._transport import Transport
from qeet_id.types.operations import (
    AnalyticsOverview,
    AnalyticsOverviewParams,
    AnomalySuspension,
    AuditAnomaly,
    AuditAnomalySettings,
    AuditAnomalySettingsUpdateParams,
    AuditAnomalySummary,
    AuditChainVerification,
    AuditLogEntry,
    AuditLogListParams,
    AuditVerificationStatus,
    BillingProfile,
    CheckoutParams,
    CheckoutResult,
    EmailTemplate,
    EmailTemplateContent,
    EmailTemplatePreview,
    EncryptionKeyPolicy,
    Entitlements,
    ErasureRequest,
    ExportRequest,
    Invoice,
    LogSink,
    LogSinkCreateParams,
    LogSinkTestResult,
    OrganizationRateLimits,
    PaymentMethod,
    PrivilegeAlertSettings,
    PrivilegeAlertSettingsUpdateParams,
    RateLimitsUpdateParams,
    RetentionPolicy,
    RetentionPreview,
    RetentionRun,
    Subscription,
    SubscriptionCancellation,
)

__all__ = [
    "GDPR",
    "Analytics",
    "AuditAnomalies",
    "AuditLogs",
    "Billing",
    "EmailTemplates",
    "EncryptionKeys",
    "GDPRErasures",
    "GDPRExports",
    "LogSinks",
    "RateLimits",
    "Retention",
]


class AuditAnomalies(APIResource):
    """Behavioural anomalies found in the audit log."""

    def list(
        self,
        organization_id: str,
        /,
        *,
        status: Literal["open", "resolved"] | None = None,
        limit: int | None = None,
        request_options: RequestOptions | None = None,
    ) -> ListResult[AuditAnomaly]:
        return self._list(
            path("/v1/organizations/{}/audit/anomalies", organization_id),
            {"status": status, "limit": limit},
            request_options=request_options,
        )

    def get_summary(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> AuditAnomalySummary:
        return self._request(
            "GET",
            path("/v1/organizations/{}/audit/anomalies/summary", organization_id),
            request_options=request_options,
        )

    def resolve(
        self, organization_id: str, anomaly_id: str, /, *, request_options: RequestOptions | None = None
    ) -> None:
        self._request(
            "POST",
            path("/v1/organizations/{}/audit/anomalies/{}/resolve", organization_id, anomaly_id),
            request_options=request_options,
        )

    def suspend(
        self, organization_id: str, anomaly_id: str, /, *, request_options: RequestOptions | None = None
    ) -> AnomalySuspension:
        """Suspend the account an open anomaly is about, as ``users.update`` would, and resolve it as suspended."""
        return self._request(
            "POST",
            path("/v1/organizations/{}/audit/anomalies/{}/suspend", organization_id, anomaly_id),
            request_options=request_options,
        )

    def get_privilege_alert_settings(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> PrivilegeAlertSettings:
        """The dormant-admin and grant-spike alert settings, or the defaults."""
        return self._request(
            "GET",
            path("/v1/organizations/{}/audit/privilege-alert-settings", organization_id),
            request_options=request_options,
        )

    def update_privilege_alert_settings(
        self,
        organization_id: str,
        /,
        *,
        request_options: RequestOptions | None = None,
        **settings: Unpack[PrivilegeAlertSettingsUpdateParams],
    ) -> PrivilegeAlertSettings:
        """Replace the alert settings, every part in full; leaving the defaults needs privilege_alerts."""
        return self._request(
            "PUT",
            path("/v1/organizations/{}/audit/privilege-alert-settings", organization_id),
            json=settings,
            request_options=request_options,
        )

    def get_settings(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> AuditAnomalySettings:
        return self._request(
            "GET", path("/v1/organizations/{}/audit/anomaly-settings", organization_id), request_options=request_options
        )

    def update_settings(
        self,
        organization_id: str,
        /,
        *,
        request_options: RequestOptions | None = None,
        **settings: Unpack[AuditAnomalySettingsUpdateParams],
    ) -> AuditAnomalySettings:
        """Replace the anomaly-detection settings: all three are required, as a left-out one would be stored as off."""
        return self._request(
            "PUT",
            path("/v1/organizations/{}/audit/anomaly-settings", organization_id),
            json=settings,
            request_options=request_options,
        )


class AuditLogs(APIResource):
    """The hash-chained audit log and its integrity."""

    __slots__ = ("anomalies",)

    def __init__(self, transport: Transport) -> None:
        super().__init__(transport)
        self.anomalies = AuditAnomalies(transport)
        """Behavioural anomalies found in the log."""

    def list(
        self,
        organization_id: str,
        /,
        *,
        request_options: RequestOptions | None = None,
        **params: Unpack[AuditLogListParams],
    ) -> Page[AuditLogEntry]:
        """List entries, newest first. ``from_`` and ``to`` bound ``created_at``."""
        return self._paginate(
            path("/v1/organizations/{}/audit", organization_id), params, request_options=request_options
        )

    def verify(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> AuditChainVerification:
        """Walk the whole chain now and recompute every row's hash. Changes nothing."""
        return self._request(
            "GET", path("/v1/organizations/{}/audit/verify", organization_id), request_options=request_options
        )

    def get_verification_status(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> AuditVerificationStatus:
        """The latest scheduled verification's outcome."""
        return self._request(
            "GET", path("/v1/organizations/{}/audit/verification", organization_id), request_options=request_options
        )


class Analytics(APIResource):
    """Sign-in analytics."""

    def get_overview(
        self,
        organization_id: str,
        /,
        *,
        request_options: RequestOptions | None = None,
        **params: Unpack[AnalyticsOverviewParams],
    ) -> AnalyticsOverview:
        """The sign-in dashboard; a range with ``from_`` and ``to``, or ``days``, adds ``range``."""
        return self._request(
            "GET",
            path("/v1/organizations/{}/analytics/overview", organization_id),
            query=params,
            request_options=request_options,
        )


class Billing(APIResource):
    """The organization's Qeet ID billing: subscription, invoices and plan."""

    def get_subscription(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> Subscription:
        return self._request(
            "GET", path("/v1/organizations/{}/billing/subscription", organization_id), request_options=request_options
        )

    def update_subscription(
        self,
        organization_id: str,
        /,
        *,
        plan_code: str,
        currency: str,
        request_options: RequestOptions | None = None,
    ) -> Subscription:
        """Change the plan or currency."""
        return self._request(
            "PUT",
            path("/v1/organizations/{}/billing/subscription", organization_id),
            json={"plan_code": plan_code, "currency": currency},
            request_options=request_options,
        )

    def cancel_subscription(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> SubscriptionCancellation:
        """End the subscription at the end of the current period."""
        return self._request(
            "POST",
            path("/v1/organizations/{}/billing/subscription/cancel", organization_id),
            request_options=request_options,
        )

    def checkout(
        self,
        organization_id: str,
        /,
        *,
        idempotency_key: str | None = None,
        request_options: RequestOptions | None = None,
        **params: Unpack[CheckoutParams],
    ) -> CheckoutResult:
        """Start a checkout for a plan. Idempotent: safe to retry."""
        return self._request(
            "POST",
            path("/v1/organizations/{}/billing/checkout", organization_id),
            json=params,
            idempotent=True,
            idempotency_key=idempotency_key,
            request_options=request_options,
        )

    def list_invoices(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> ListResult[Invoice]:
        return self._list(
            path("/v1/organizations/{}/billing/invoices", organization_id), request_options=request_options
        )

    def pay_invoice(
        self,
        organization_id: str,
        invoice_id: str,
        /,
        *,
        success_url: str,
        cancel_url: str,
        idempotency_key: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> CheckoutResult:
        """Start paying an open invoice. Idempotent: safe to retry."""
        return self._request(
            "POST",
            path("/v1/organizations/{}/billing/invoices/{}/pay", organization_id, invoice_id),
            json={"success_url": success_url, "cancel_url": cancel_url},
            idempotent=True,
            idempotency_key=idempotency_key,
            request_options=request_options,
        )

    def get_payment_method(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> PaymentMethod | None:
        """The card or mandate on file, or ``None``."""
        body = self._request(
            "GET", path("/v1/organizations/{}/billing/payment-method", organization_id), request_options=request_options
        )
        return body.get("payment_method") if isinstance(body, dict) else None

    def get_profile(self, organization_id: str, /, *, request_options: RequestOptions | None = None) -> BillingProfile:
        return self._request(
            "GET", path("/v1/organizations/{}/billing/profile", organization_id), request_options=request_options
        )

    def update_profile(
        self,
        organization_id: str,
        /,
        *,
        request_options: RequestOptions | None = None,
        **profile: Unpack[BillingProfile],
    ) -> BillingProfile:
        return self._request(
            "PUT",
            path("/v1/organizations/{}/billing/profile", organization_id),
            json=profile,
            request_options=request_options,
        )

    def get_entitlements(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> Entitlements:
        """The plan's features and limits."""
        return self._request(
            "GET", path("/v1/organizations/{}/entitlements", organization_id), request_options=request_options
        )

    def get_usage(self, organization_id: str, /, *, request_options: RequestOptions | None = None) -> dict[str, int]:
        """How much of each limit is used."""
        body = self._request(
            "GET", path("/v1/organizations/{}/entitlements/usage", organization_id), request_options=request_options
        )
        usage = body.get("usage") if isinstance(body, dict) else None
        return dict(usage) if isinstance(usage, dict) else {}


class GDPRErasures(APIResource):
    """Erasure requests (the right to be forgotten)."""

    def create(
        self, *, organization_id: str, user_id: str, reason: str, request_options: RequestOptions | None = None
    ) -> ErasureRequest:
        """Request a user's erasure, after a grace period."""
        return self._request(
            "POST",
            "/v1/gdpr/purge",
            json={"organization_id": organization_id, "user_id": user_id, "reason": reason},
            request_options=request_options,
        )

    def list(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> ListResult[ErasureRequest]:
        return self._list(path("/v1/organizations/{}/gdpr/purge", organization_id), request_options=request_options)

    def cancel(self, request_id: str, /, *, request_options: RequestOptions | None = None) -> None:
        """Cancel a request still in its grace period."""
        self._request("DELETE", path("/v1/gdpr/purge/{}", request_id), request_options=request_options)


class GDPRExports(APIResource):
    """Data export requests (the right of access)."""

    def create(
        self, *, organization_id: str, user_id: str, request_options: RequestOptions | None = None
    ) -> ExportRequest:
        """Start an export. It runs in the background: poll ``get`` until ``status`` is ``ready`` or ``failed``."""
        return self._request(
            "POST",
            "/v1/gdpr/export",
            json={"organization_id": organization_id, "user_id": user_id},
            request_options=request_options,
        )

    def get(
        self, organization_id: str, export_id: str, /, *, request_options: RequestOptions | None = None
    ) -> ExportRequest:
        return self._request(
            "GET",
            path("/v1/organizations/{}/gdpr/export/{}", organization_id, export_id),
            request_options=request_options,
        )

    def list(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> ListResult[ExportRequest]:
        return self._list(path("/v1/organizations/{}/gdpr/export", organization_id), request_options=request_options)


class GDPR(APIResource):
    """Data-subject requests: erasure and export."""

    __slots__ = ("erasures", "exports")

    def __init__(self, transport: Transport) -> None:
        super().__init__(transport)
        self.erasures = GDPRErasures(transport)
        self.exports = GDPRExports(transport)


class EmailTemplates(APIResource):
    """The organization's email templates. The set is fixed; each can be overridden and reset."""

    def list(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> ListResult[EmailTemplate]:
        return self._list(
            path("/v1/organizations/{}/email-templates", organization_id), request_options=request_options
        )

    def get(self, organization_id: str, key: str, /, *, request_options: RequestOptions | None = None) -> EmailTemplate:
        return self._request(
            "GET",
            path("/v1/organizations/{}/email-templates/{}", organization_id, key),
            request_options=request_options,
        )

    def update(
        self,
        organization_id: str,
        key: str,
        /,
        *,
        request_options: RequestOptions | None = None,
        **content: Unpack[EmailTemplateContent],
    ) -> EmailTemplate:
        """Save the organization's own version of a template: its words, translations and default language."""
        return self._request(
            "PUT",
            path("/v1/organizations/{}/email-templates/{}", organization_id, key),
            json=content,
            request_options=request_options,
        )

    def reset(
        self, organization_id: str, key: str, /, *, request_options: RequestOptions | None = None
    ) -> EmailTemplate:
        """Discard the override, going back to the platform's default."""
        return self._request(
            "DELETE",
            path("/v1/organizations/{}/email-templates/{}", organization_id, key),
            request_options=request_options,
        )

    def preview(
        self,
        organization_id: str,
        key: str,
        /,
        *,
        vars: Mapping[str, str] | None = None,
        locale: str | None = None,
        draft: EmailTemplateContent | None = None,
        request_options: RequestOptions | None = None,
    ) -> EmailTemplatePreview:
        """Render a template as it is sent, or unsaved ``draft`` words, with sample values. Sends nothing."""
        body = {"vars": vars, "locale": locale, "draft": draft}
        return self._request(
            "POST",
            path("/v1/organizations/{}/email-templates/{}/preview", organization_id, key),
            json={k: v for k, v in body.items() if v is not None},
            retry_safe=True,
            request_options=request_options,
        )

    def send_test(
        self,
        organization_id: str,
        key: str,
        /,
        *,
        draft: EmailTemplateContent,
        locale: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> None:
        """Send a draft to the caller's own address."""
        body: dict[str, object] = {"draft": draft}
        if locale is not None:
            body["locale"] = locale
        self._request(
            "POST",
            path("/v1/organizations/{}/email-templates/{}/test", organization_id, key),
            json=body,
            request_options=request_options,
        )


class Retention(APIResource):
    """The organization's data-retention policy."""

    def get(self, organization_id: str, /, *, request_options: RequestOptions | None = None) -> RetentionPolicy:
        return self._request(
            "GET", path("/v1/organizations/{}/retention", organization_id), request_options=request_options
        )

    def update(
        self,
        organization_id: str,
        /,
        *,
        deleted_users_enabled: bool,
        deleted_users_days: int,
        request_options: RequestOptions | None = None,
    ) -> RetentionPolicy:
        """Purge soft-deleted users ``deleted_users_days`` (1 to 3650) after deletion, when enabled."""
        return self._request(
            "PUT",
            path("/v1/organizations/{}/retention", organization_id),
            json={"deleted_users_enabled": deleted_users_enabled, "deleted_users_days": deleted_users_days},
            request_options=request_options,
        )

    def preview(self, organization_id: str, /, *, request_options: RequestOptions | None = None) -> RetentionPreview:
        """Count what the policy would purge now. Deletes nothing."""
        return self._request(
            "POST",
            path("/v1/organizations/{}/retention/preview", organization_id),
            retry_safe=True,
            request_options=request_options,
        )

    def run(self, organization_id: str, /, *, request_options: RequestOptions | None = None) -> RetentionRun:
        """Purge what is due now, ahead of the scheduled run."""
        return self._request(
            "POST", path("/v1/organizations/{}/retention/run", organization_id), request_options=request_options
        )


class EncryptionKeys(APIResource):
    """What protects the organization's stored secrets. Not found while key management is off."""

    def get(self, organization_id: str, /, *, request_options: RequestOptions | None = None) -> EncryptionKeyPolicy:
        return self._request(
            "GET", path("/v1/organizations/{}/encryption-keys", organization_id), request_options=request_options
        )


class LogSinks(APIResource):
    """Audit-log streaming to SIEMs."""

    def create(
        self,
        organization_id: str,
        /,
        *,
        request_options: RequestOptions | None = None,
        **params: Unpack[LogSinkCreateParams],
    ) -> LogSink:
        return self._request(
            "POST",
            path("/v1/organizations/{}/log-sinks", organization_id),
            json=params,
            request_options=request_options,
        )

    def list(self, organization_id: str, /, *, request_options: RequestOptions | None = None) -> ListResult[LogSink]:
        return self._list(path("/v1/organizations/{}/log-sinks", organization_id), request_options=request_options)

    def set_enabled(
        self, organization_id: str, sink_id: str, /, enabled: bool, *, request_options: RequestOptions | None = None
    ) -> None:
        """Switch streaming to the sink on or off."""
        self._request(
            "PATCH",
            path("/v1/organizations/{}/log-sinks/{}", organization_id, sink_id),
            json={"enabled": enabled},
            request_options=request_options,
        )

    def delete(self, organization_id: str, sink_id: str, /, *, request_options: RequestOptions | None = None) -> None:
        self._request(
            "DELETE",
            path("/v1/organizations/{}/log-sinks/{}", organization_id, sink_id),
            request_options=request_options,
        )

    def test(
        self, organization_id: str, sink_id: str, /, *, request_options: RequestOptions | None = None
    ) -> LogSinkTestResult:
        """Send a test event to a saved sink."""
        return self._request(
            "POST",
            path("/v1/organizations/{}/log-sinks/{}/test", organization_id, sink_id),
            request_options=request_options,
        )

    def test_destination(
        self,
        organization_id: str,
        /,
        *,
        request_options: RequestOptions | None = None,
        **params: Unpack[LogSinkCreateParams],
    ) -> LogSinkTestResult:
        """Send a test event to a destination before saving it."""
        return self._request(
            "POST",
            path("/v1/organizations/{}/log-sinks/test", organization_id),
            json=params,
            request_options=request_options,
        )


class RateLimits(APIResource):
    """The organization's rate limits."""

    def get(self, organization_id: str, /, *, request_options: RequestOptions | None = None) -> OrganizationRateLimits:
        return self._request(
            "GET", path("/v1/organizations/{}/rate-limits", organization_id), request_options=request_options
        )

    def update(
        self,
        organization_id: str,
        /,
        *,
        request_options: RequestOptions | None = None,
        **params: Unpack[RateLimitsUpdateParams],
    ) -> OrganizationRateLimits:
        """Set the buckets given; the others keep their values."""
        return self._request(
            "PUT",
            path("/v1/organizations/{}/rate-limits", organization_id),
            json=params,
            request_options=request_options,
        )

    def reset(self, organization_id: str, /, *, request_options: RequestOptions | None = None) -> None:
        """Go back to the platform defaults."""
        self._request(
            "DELETE", path("/v1/organizations/{}/rate-limits", organization_id), request_options=request_options
        )
