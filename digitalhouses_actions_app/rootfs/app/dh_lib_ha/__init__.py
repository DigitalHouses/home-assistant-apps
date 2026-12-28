"""Native HAOS API helpers and App-owned persistent Core transport."""
from .api import HAError, CoreAPI, SupervisorAPI, RegistryAPI, authenticate, command
from .timezone import HATimezone, valid_zone

from .client import HAClient, HAUnavailable, HAOutcomeUnknown, HACommandError

VERSION = "2.2.0"
