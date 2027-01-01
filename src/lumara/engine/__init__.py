"""Business rules, services, models, and the ports that adapters implement.

This layer is plain Python. It never imports a GUI, database, network, or PDF library,
and it never imports `lumara.adapters`, `lumara.ui`, or `lumara.app`. Industry terms
belong in pack data.
"""

from __future__ import annotations
