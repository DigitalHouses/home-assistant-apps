"""Native HAOS API helpers; no independent runtime or polling."""
from .api import HAError, CoreAPI, SupervisorAPI, RegistryAPI, authenticate, command
from .timezone import HATimezone, valid_zone

VERSION = "1.1.0"
