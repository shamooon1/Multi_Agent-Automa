from django.db import models


class IdempotencyRecord(models.Model):
    """Durable ledger of successfully completed mutating tool calls.

    ``key`` is the SHA-256 digest of session, step, tool name and normalized
    redacted arguments. Raw arguments and secrets are deliberately not stored.
    """

    STATUS_IN_PROGRESS = "in_progress"
    STATUS_COMPLETED = "completed"
    STATUS_CHOICES = (
        (STATUS_IN_PROGRESS, "In progress"),
        (STATUS_COMPLETED, "Completed"),
    )

    key = models.CharField(max_length=64, primary_key=True)
    session_id = models.CharField(max_length=128, db_index=True)
    step_id = models.CharField(max_length=128)
    tool_name = models.CharField(max_length=256)
    arguments_hash = models.CharField(max_length=64)
    status = models.CharField(
        max_length=16, choices=STATUS_CHOICES, default=STATUS_IN_PROGRESS
    )
    toolkit = models.CharField(max_length=128, blank=True, default="")
    result_success = models.BooleanField(default=False)
    result_data = models.JSONField(default=dict, blank=True)
    result_error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "engine_idempotencyrecord"
        ordering = ["-created_at"]
        indexes = [
            models.Index(
                fields=["session_id", "step_id", "tool_name"],
                name="engine_idem_session_idx",
            )
        ]

    def __str__(self) -> str:
        return f"{self.tool_name} ({self.status})"


class Agent(models.Model):
    """Data-driven agent roster entry used by the Supervisor planner.

    Only ``agent_id``, ``name`` and ``description`` are exposed to the planner
    model. ``system_prompt``, ``tool_ids``, ``model`` and ``risk_overrides``
    are reserved for later Universal Worker binding phases.
    """

    agent_id = models.CharField(max_length=64, primary_key=True)
    name = models.CharField(max_length=128)
    description = models.TextField()
    system_prompt = models.TextField()
    tool_ids = models.JSONField(default=list)
    model = models.CharField(max_length=128, default="gemini-3.5-flash-lite")
    risk_overrides = models.JSONField(default=dict)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "engine_agent"
        ordering = ["agent_id"]

    def __str__(self) -> str:
        return f"{self.name} ({self.agent_id})"


class Toolkit(models.Model):
    """A Composio toolkit discovered from the provider catalog."""

    SYNC_PENDING = "pending"
    SYNC_SYNCED = "synced"
    SYNC_FAILED = "failed"
    SYNC_STATUS_CHOICES = (
        (SYNC_PENDING, "Pending"),
        (SYNC_SYNCED, "Synced"),
        (SYNC_FAILED, "Failed"),
    )

    slug = models.SlugField(max_length=128, unique=True)
    name = models.CharField(max_length=128)
    description = models.TextField(blank=True, default="")
    domains = models.JSONField(default=list, blank=True)
    is_enabled = models.BooleanField(default=True)
    sync_status = models.CharField(
        max_length=16, choices=SYNC_STATUS_CHOICES, default=SYNC_PENDING
    )
    last_synced_at = models.DateTimeField(null=True, blank=True)
    tool_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "engine_toolkit"
        ordering = ["slug"]

    def __str__(self) -> str:
        return self.name


class ManagedTool(models.Model):
    """A single Composio tool managed by the local database."""

    RISK_LOW = "low"
    RISK_MEDIUM = "medium"
    RISK_HIGH = "high"
    RISK_LEVEL_CHOICES = (
        (RISK_LOW, "Low"),
        (RISK_MEDIUM, "Medium"),
        (RISK_HIGH, "High"),
    )

    slug = models.CharField(max_length=256, unique=True)
    name = models.CharField(max_length=256)
    description = models.TextField(blank=True, default="")
    toolkit = models.ForeignKey(
        Toolkit, on_delete=models.CASCADE, related_name="tools"
    )
    input_schema = models.JSONField(default=dict, blank=True)
    output_schema = models.JSONField(default=dict, blank=True)
    domains = models.JSONField(default=list, blank=True)
    risk_level = models.CharField(
        max_length=16, choices=RISK_LEVEL_CHOICES, default=RISK_MEDIUM
    )
    is_enabled = models.BooleanField(default=False)
    is_discoverable = models.BooleanField(default=True)
    is_mutating = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "engine_managedtool"
        ordering = ["slug"]

    def __str__(self) -> str:
        return self.name


class AgentToolkit(models.Model):
    """An explicit toolkit grant for an agent."""

    agent = models.ForeignKey(
        Agent, on_delete=models.CASCADE, related_name="toolkit_links"
    )
    toolkit = models.ForeignKey(
        Toolkit, on_delete=models.CASCADE, related_name="agent_links"
    )
    is_enabled = models.BooleanField(default=True)
    priority = models.PositiveIntegerField(default=100)

    class Meta:
        db_table = "engine_agenttoolkit"
        ordering = ["agent_id", "priority", "toolkit_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["agent", "toolkit"],
                name="engine_agent_toolkit_uniq",
            )
        ]

    def __str__(self) -> str:
        return f"{self.agent_id} -> {self.toolkit_id}"


class AgentToolPermission(models.Model):
    """A per-agent grant for one managed tool."""

    agent = models.ForeignKey(
        Agent, on_delete=models.CASCADE, related_name="tool_permissions"
    )
    tool = models.ForeignKey(
        ManagedTool, on_delete=models.CASCADE, related_name="agent_permissions"
    )
    is_enabled = models.BooleanField(default=True)
    is_default = models.BooleanField(default=False)

    class Meta:
        db_table = "engine_agenttoolpermission"
        ordering = ["agent_id", "tool_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["agent", "tool"],
                name="engine_agent_tool_permission_uniq",
            )
        ]

    def __str__(self) -> str:
        return f"{self.agent_id} -> {self.tool_id}"
