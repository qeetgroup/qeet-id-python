"""Access: who may do what, and how people sign in (access.yaml)."""

from collections.abc import Mapping, Sequence
from typing import Any, Literal, Unpack

from qeet_id._async._resource import AsyncAPIResource
from qeet_id._options import RequestOptions
from qeet_id._pagination import AsyncPaginator, ListResult
from qeet_id._request import path
from qeet_id.types.access import (
    Anomaly,
    AnomalySummary,
    AuthPolicy,
    AuthPolicyUpdateParams,
    AuthPolicyUsage,
    AuthzenAction,
    AuthzenEntity,
    BotActivity,
    BotSettings,
    DecisionLogEntry,
    DecisionSource,
    EffectivePermissions,
    Evaluation,
    EvaluationRequest,
    Evaluations,
    EvaluationsOptions,
    IPRule,
    IPRuleCheck,
    IPRuleEnforcement,
    IPRuleList,
    Permission,
    PermissionDecision,
    PhoneSignInSettings,
    RelationDecision,
    RelationGraph,
    RelationObject,
    RelationObjectType,
    RelationTuple,
    RiskSettings,
    RiskSettingsUpdateParams,
    Role,
    RoleHolders,
    SecurityPolicy,
    SecurityPolicyUpdateParams,
)

__all__ = [
    "AsyncAuthPolicies",
    "AsyncDecisions",
    "AsyncIPRules",
    "AsyncPermissions",
    "AsyncRelationships",
    "AsyncRoles",
    "AsyncSecurityPolicies",
    "AsyncThreatDetection",
]


def _without_none(**fields: Any) -> dict[str, Any]:
    return {key: value for key, value in fields.items() if value is not None}


class AsyncRoles(AsyncAPIResource):
    """Roles, the permissions they grant, and who holds them."""

    async def list(self, organization_id: str, /, *, request_options: RequestOptions | None = None) -> ListResult[Role]:
        """List the organization's roles, built-in and custom."""
        return await self._list(path("/v1/organizations/{}/roles", organization_id), request_options=request_options)

    async def create(
        self,
        organization_id: str,
        /,
        name: str,
        *,
        description: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> Role:
        """Create a custom role with no permissions; grant them with ``grant_permission`` or ``set_permissions``."""
        return await self._request(
            "POST",
            path("/v1/organizations/{}/roles", organization_id),
            json=_without_none(name=name, description=description),
            request_options=request_options,
        )

    async def update(
        self,
        organization_id: str,
        role_id: str,
        /,
        *,
        name: str | None = None,
        description: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> Role:
        """Rename a custom role or change its description."""
        return await self._request(
            "PATCH",
            path("/v1/organizations/{}/roles/{}", organization_id, role_id),
            json=_without_none(name=name, description=description),
            request_options=request_options,
        )

    async def delete(
        self, organization_id: str, role_id: str, /, *, request_options: RequestOptions | None = None
    ) -> None:
        """Delete a custom role. Refused with 409 ``rbac.role_in_use`` while anyone holds it."""
        await self._request(
            "DELETE", path("/v1/organizations/{}/roles/{}", organization_id, role_id), request_options=request_options
        )

    async def list_permissions(
        self, role_id: str, /, *, request_options: RequestOptions | None = None
    ) -> ListResult[Permission]:
        """List the permissions the role grants."""
        return await self._list(path("/v1/roles/{}/permissions", role_id), request_options=request_options)

    async def set_permissions(
        self,
        organization_id: str,
        role_id: str,
        /,
        permission_ids: Sequence[str],
        *,
        request_options: RequestOptions | None = None,
    ) -> ListResult[Permission]:
        """Make ``permission_ids`` the whole of a custom role's permissions, in one step, and return them."""
        body = await self._request(
            "PUT",
            path("/v1/organizations/{}/roles/{}/permissions", organization_id, role_id),
            json={"permission_ids": [*permission_ids]},
            request_options=request_options,
        )
        return ListResult.from_response(body)

    async def grant_permission(
        self, role_id: str, permission_id: str, /, *, request_options: RequestOptions | None = None
    ) -> None:
        """Grant one permission to a role. Granting it twice changes nothing."""
        await self._request(
            "POST", path("/v1/roles/{}/permissions/{}", role_id, permission_id), request_options=request_options
        )

    async def revoke_permission(
        self, role_id: str, permission_id: str, /, *, request_options: RequestOptions | None = None
    ) -> None:
        await self._request(
            "DELETE", path("/v1/roles/{}/permissions/{}", role_id, permission_id), request_options=request_options
        )

    async def list_holders(
        self,
        organization_id: str,
        role_id: str,
        /,
        *,
        limit: int | None = None,
        cursor: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> RoleHolders:
        """One page of the people holding the role, and every group granted it."""
        return await self._request(
            "GET",
            path("/v1/organizations/{}/roles/{}/holders", organization_id, role_id),
            query={"limit": limit, "cursor": cursor},
            request_options=request_options,
        )

    async def assign(
        self, organization_id: str, user_id: str, role_id: str, /, *, request_options: RequestOptions | None = None
    ) -> None:
        """Assign a role to a user in the organization. Assigning it twice changes nothing."""
        await self._request(
            "POST",
            path("/v1/users/{}/organizations/{}/roles/{}", user_id, organization_id, role_id),
            request_options=request_options,
        )

    async def unassign(
        self, organization_id: str, user_id: str, role_id: str, /, *, request_options: RequestOptions | None = None
    ) -> None:
        """Remove a directly assigned role from a user. A group may still grant it."""
        await self._request(
            "DELETE",
            path("/v1/users/{}/organizations/{}/roles/{}", user_id, organization_id, role_id),
            request_options=request_options,
        )


class AsyncPermissions(AsyncAPIResource):
    """Permission checks and the permission catalogue."""

    async def list(self, *, request_options: RequestOptions | None = None) -> ListResult[Permission]:
        """The platform's permission catalogue."""
        return await self._list("/v1/permissions", request_options=request_options)

    async def check(
        self, *, user_id: str, organization_id: str, permission: str, request_options: RequestOptions | None = None
    ) -> bool:
        """Whether the user may use the permission: roles and attribute policies composed (a deny wins)."""
        decision = await self._request(
            "GET",
            "/v1/check",
            query={"user_id": user_id, "organization_id": organization_id, "permission": permission},
            request_options=request_options,
        )
        return isinstance(decision, dict) and decision.get("allowed") is True

    async def explain(
        self, *, user_id: str, organization_id: str, permission: str, request_options: RequestOptions | None = None
    ) -> PermissionDecision:
        """``check`` with its reasons: the deciding model and rule, and the grants or the reason for a deny."""
        return await self._request(
            "GET",
            "/v1/check",
            query={"user_id": user_id, "organization_id": organization_id, "permission": permission, "explain": True},
            request_options=request_options,
        )

    async def list_effective(
        self, organization_id: str, user_id: str, /, *, request_options: RequestOptions | None = None
    ) -> EffectivePermissions:
        """Every permission the user holds in the organization, directly or through groups."""
        body = await self._request(
            "GET",
            path("/v1/users/{}/organizations/{}/permissions", user_id, organization_id),
            request_options=request_options,
        )
        body = body if isinstance(body, dict) else {}
        return {"permissions": body.get("permissions") or [], "grants": body.get("grants") or []}


class AsyncRelationships(AsyncAPIResource):
    """Relationship tuples (ReBAC) and relationship checks."""

    async def create(
        self,
        organization_id: str,
        /,
        *,
        object: str,
        relation: str,
        subject: str,
        request_options: RequestOptions | None = None,
    ) -> RelationTuple:
        """Write a tuple: ``subject`` holds ``relation`` on ``object``."""
        return await self._request(
            "POST",
            path("/v1/organizations/{}/relation-tuples", organization_id),
            json={"object": object, "relation": relation, "subject": subject},
            request_options=request_options,
        )

    async def list(
        self,
        organization_id: str,
        /,
        *,
        object: str | None = None,
        subject: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> ListResult[RelationTuple]:
        """List the tuples on an object (who has what on it) or of a subject (what it reaches). Give one.

        Raises:
            ValueError: unless exactly one of ``object`` and ``subject`` is given.
        """
        if (object is None) == (subject is None):
            raise ValueError("Give exactly one of object and subject.")
        return await self._list(
            path("/v1/organizations/{}/relation-tuples", organization_id),
            {"object": object, "subject": subject},
            request_options=request_options,
        )

    async def delete(
        self, organization_id: str, tuple_id: str, /, *, request_options: RequestOptions | None = None
    ) -> None:
        await self._request(
            "DELETE",
            path("/v1/organizations/{}/relation-tuples/{}", organization_id, tuple_id),
            request_options=request_options,
        )

    async def check(
        self,
        organization_id: str,
        /,
        *,
        object: str,
        relation: str,
        user_id: str,
        request_options: RequestOptions | None = None,
    ) -> bool:
        """Whether the user holds the relation on the object, following usersets."""
        decision = await self._check(organization_id, object, relation, user_id, explain=False, options=request_options)
        return decision.get("allowed") is True

    async def explain(
        self,
        organization_id: str,
        /,
        *,
        object: str,
        relation: str,
        user_id: str,
        request_options: RequestOptions | None = None,
    ) -> RelationDecision:
        """``check`` with its reasons: the deciding model and the path of tuples."""
        return await self._check(organization_id, object, relation, user_id, explain=True, options=request_options)

    async def _check(
        self,
        organization_id: str,
        obj: str,
        relation: str,
        user_id: str,
        *,
        explain: bool,
        options: RequestOptions | None,
    ) -> RelationDecision:
        return await self._request(
            "POST",
            path("/v1/organizations/{}/relation-tuples/check", organization_id),
            query={"explain": True if explain else None},
            json={"object": obj, "relation": relation, "user_id": user_id},
            retry_safe=True,
            request_options=options,
        )

    async def graph(
        self,
        organization_id: str,
        /,
        *,
        object: str,
        relation: str,
        depth: int | None = None,
        request_options: RequestOptions | None = None,
    ) -> RelationGraph:
        """The graph of identities reachable from an object and relation, up to ``depth`` hops (1 to 10)."""
        return await self._request(
            "GET",
            path("/v1/organizations/{}/relation-tuples/graph", organization_id),
            query={"object": object, "relation": relation, "depth": depth},
            request_options=request_options,
        )

    async def list_types(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> ListResult[RelationObjectType]:
        """The object types the tuples name, with counts."""
        return await self._list(
            path("/v1/organizations/{}/relation-tuples/types", organization_id), request_options=request_options
        )

    def list_objects(
        self,
        organization_id: str,
        /,
        *,
        type: str,
        limit: int | None = None,
        cursor: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> AsyncPaginator[RelationObject]:
        """The objects of one type the tuples name, a page at a time."""
        return self._paginate(
            path("/v1/organizations/{}/relation-tuples/objects", organization_id),
            {"type": type, "limit": limit, "cursor": cursor},
            request_options=request_options,
        )


class AsyncDecisions(AsyncAPIResource):
    """OpenID AuthZEN evaluations over every authorization model, and the log of decisions made."""

    async def evaluate(
        self,
        organization_id: str,
        /,
        *,
        subject: AuthzenEntity,
        action: AuthzenAction,
        resource: AuthzenEntity | None = None,
        context: Mapping[str, Any] | None = None,
        request_options: RequestOptions | None = None,
    ) -> Evaluation:
        """Evaluate one AuthZEN request.

        With ``resource["type"]`` ``"permission"``, ``action["name"]`` is a permission key;
        otherwise the resource is ``type:id`` and ``action["name"]`` a relation.
        """
        return await self._request(
            "POST",
            path("/v1/organizations/{}/access/v1/evaluation", organization_id),
            json=_without_none(subject=subject, resource=resource, action=action, context=context),
            retry_safe=True,
            request_options=request_options,
        )

    async def evaluate_many(
        self,
        organization_id: str,
        /,
        evaluations: Sequence[EvaluationRequest],
        *,
        subject: AuthzenEntity | None = None,
        resource: AuthzenEntity | None = None,
        action: AuthzenAction | None = None,
        context: Mapping[str, Any] | None = None,
        options: EvaluationsOptions | None = None,
        request_options: RequestOptions | None = None,
    ) -> Evaluations:
        """Evaluate several AuthZEN requests; decisions come back in request order.

        ``subject``, ``resource``, ``action`` and ``context`` are defaults each evaluation may replace.
        """
        body = await self._request(
            "POST",
            path("/v1/organizations/{}/access/v1/evaluations", organization_id),
            json=_without_none(
                subject=subject,
                resource=resource,
                action=action,
                context=context,
                evaluations=[*evaluations],
                options=options,
            ),
            retry_safe=True,
            request_options=request_options,
        )
        return {"evaluations": (body.get("evaluations") if isinstance(body, dict) else None) or []}

    def list(
        self,
        organization_id: str,
        /,
        *,
        subject: str | None = None,
        source: DecisionSource | None = None,
        allowed: bool | None = None,
        days: int | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> AsyncPaginator[DecisionLogEntry]:
        """The access decisions the organization asked for, newest first, ``days`` back."""
        return self._paginate(
            path("/v1/organizations/{}/authorization/decisions", organization_id),
            {"subject": subject, "source": source, "allowed": allowed, "days": days, "limit": limit, "cursor": cursor},
            request_options=request_options,
        )


class AsyncAuthPolicies(AsyncAPIResource):
    """The organization's sign-in policy: methods, password rules and lockout."""

    async def get(self, organization_id: str, /, *, request_options: RequestOptions | None = None) -> AuthPolicy:
        return await self._request(
            "GET", path("/v1/organizations/{}/auth-policy", organization_id), request_options=request_options
        )

    async def update(
        self,
        organization_id: str,
        /,
        *,
        request_options: RequestOptions | None = None,
        **policy: Unpack[AuthPolicyUpdateParams],
    ) -> AuthPolicy:
        """Replace the policy. Read it first and send it back whole."""
        return await self._request(
            "PUT",
            path("/v1/organizations/{}/auth-policy", organization_id),
            json=policy,
            request_options=request_options,
        )

    async def get_usage(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> AuthPolicyUsage:
        """How the organization's people sign in: who would be locked out by turning a method off."""
        return await self._request(
            "GET", path("/v1/organizations/{}/auth-policy/usage", organization_id), request_options=request_options
        )

    async def get_phone_sign_in(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> PhoneSignInSettings:
        """The organization's sign-in by phone: on or off, its channels and countries."""
        return await self._request(
            "GET", path("/v1/organizations/{}/phone-sign-in", organization_id), request_options=request_options
        )

    async def update_phone_sign_in(
        self,
        organization_id: str,
        /,
        *,
        request_options: RequestOptions | None = None,
        **settings: Unpack[PhoneSignInSettings],
    ) -> PhoneSignInSettings:
        """Replace the phone sign-in settings. Switching it on needs a plan with phone sign-in."""
        return await self._request(
            "PUT",
            path("/v1/organizations/{}/phone-sign-in", organization_id),
            json=settings,
            request_options=request_options,
        )


class AsyncSecurityPolicies(AsyncAPIResource):
    """The organization's security policy. Which addresses may sign in is ``ip_rules``."""

    async def get(self, organization_id: str, /, *, request_options: RequestOptions | None = None) -> SecurityPolicy:
        """The policy, or the platform defaults when none is saved."""
        return await self._request(
            "GET", path("/v1/organizations/{}/policy", organization_id), request_options=request_options
        )

    async def update(
        self,
        organization_id: str,
        /,
        *,
        request_options: RequestOptions | None = None,
        **params: Unpack[SecurityPolicyUpdateParams],
    ) -> SecurityPolicy:
        """Change only the fields given."""
        return await self._request(
            "PATCH", path("/v1/organizations/{}/policy", organization_id), json=params, request_options=request_options
        )

    async def replace(
        self,
        organization_id: str,
        /,
        *,
        request_options: RequestOptions | None = None,
        **policy: Unpack[SecurityPolicyUpdateParams],
    ) -> SecurityPolicy:
        """Replace the whole policy."""
        return await self._request(
            "PUT", path("/v1/organizations/{}/policy", organization_id), json=policy, request_options=request_options
        )


class AsyncIPRules(AsyncAPIResource):
    """The organization's address rules: which networks may sign in."""

    async def list(self, organization_id: str, /, *, request_options: RequestOptions | None = None) -> IPRuleList:
        body = await self._request(
            "GET", path("/v1/organizations/{}/ip-rules", organization_id), request_options=request_options
        )
        body = body if isinstance(body, dict) else {}
        return {
            "enabled": body.get("enabled") is True,
            "data": body.get("items") or [],
            "truncated": body.get("truncated") is True,
        }

    async def create(
        self,
        organization_id: str,
        /,
        *,
        action: Literal["allow", "deny"],
        cidr: str,
        label: str,
        request_options: RequestOptions | None = None,
    ) -> IPRule:
        """Add a rule for an address range, such as ``203.0.113.0/24``. Deny wins over allow."""
        return await self._request(
            "POST",
            path("/v1/organizations/{}/ip-rules", organization_id),
            json={"action": action, "cidr": cidr, "label": label},
            request_options=request_options,
        )

    async def delete(
        self, organization_id: str, rule_id: str, /, *, request_options: RequestOptions | None = None
    ) -> None:
        await self._request(
            "DELETE",
            path("/v1/organizations/{}/ip-rules/{}", organization_id, rule_id),
            request_options=request_options,
        )

    async def check(
        self, organization_id: str, /, ip: str, *, request_options: RequestOptions | None = None
    ) -> IPRuleCheck:
        """What the rules make of ``ip``: the decision a sign-in gets. Changes nothing."""
        return await self._request(
            "POST",
            path("/v1/organizations/{}/ip-rules/check", organization_id),
            json={"ip": ip},
            retry_safe=True,
            request_options=request_options,
        )

    async def set_enforcement(
        self, organization_id: str, /, enabled: bool, *, request_options: RequestOptions | None = None
    ) -> IPRuleEnforcement:
        """Turn enforcement of the rules on or off."""
        return await self._request(
            "PUT",
            path("/v1/organizations/{}/ip-rules/config", organization_id),
            json={"enabled": enabled},
            request_options=request_options,
        )


class AsyncThreatDetection(AsyncAPIResource):
    """Bot detection, adaptive-risk settings and sign-in anomalies."""

    async def get_bot_activity(
        self,
        organization_id: str,
        /,
        *,
        verdict: Literal["allowed", "challenged", "blocked"] | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> BotActivity:
        """Recent bot-detection verdicts and statistics, a page at a time."""
        return await self._request(
            "GET",
            path("/v1/organizations/{}/security/bots", organization_id),
            query={"verdict": verdict, "limit": limit, "cursor": cursor},
            request_options=request_options,
        )

    async def get_bot_settings(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> BotSettings:
        return await self._request(
            "GET", path("/v1/organizations/{}/security/bots/settings", organization_id), request_options=request_options
        )

    async def update_bot_settings(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None, **settings: Unpack[BotSettings]
    ) -> BotSettings:
        """Replace the bot-detection settings."""
        return await self._request(
            "PUT",
            path("/v1/organizations/{}/security/bots/settings", organization_id),
            json=settings,
            request_options=request_options,
        )

    async def get_risk_settings(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> RiskSettings:
        return await self._request(
            "GET", path("/v1/organizations/{}/security/risk-settings", organization_id), request_options=request_options
        )

    async def update_risk_settings(
        self,
        organization_id: str,
        /,
        *,
        request_options: RequestOptions | None = None,
        **settings: Unpack[RiskSettingsUpdateParams],
    ) -> RiskSettings:
        """Replace the risk settings."""
        return await self._request(
            "PUT",
            path("/v1/organizations/{}/security/risk-settings", organization_id),
            json=settings,
            request_options=request_options,
        )

    def list_anomalies(
        self,
        organization_id: str,
        /,
        *,
        status: Literal["open", "resolved"] | None = None,
        limit: int | None = None,
        cursor: str | None = None,
        request_options: RequestOptions | None = None,
    ) -> AsyncPaginator[Anomaly]:
        """List sign-in anomalies, newest first."""
        return self._paginate(
            path("/v1/organizations/{}/security/anomalies", organization_id),
            {"status": status, "limit": limit, "cursor": cursor},
            request_options=request_options,
        )

    async def get_anomaly_summary(
        self, organization_id: str, /, *, request_options: RequestOptions | None = None
    ) -> AnomalySummary:
        return await self._request(
            "GET",
            path("/v1/organizations/{}/security/anomalies/summary", organization_id),
            request_options=request_options,
        )

    async def resolve_anomaly(
        self, organization_id: str, anomaly_id: str, /, *, request_options: RequestOptions | None = None
    ) -> None:
        """Mark an anomaly reviewed. It blocks or revokes nothing by itself."""
        await self._request(
            "POST",
            path("/v1/organizations/{}/security/anomalies/{}/resolve", organization_id, anomaly_id),
            request_options=request_options,
        )
