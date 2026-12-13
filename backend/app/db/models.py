"""Import all SQLAlchemy ORM models so Base.metadata has complete table definitions."""

import app.agents.models  # noqa: F401
import app.modules.analytics.models  # noqa: F401
import app.modules.auth.models  # noqa: F401
import app.modules.automation.models  # noqa: F401
import app.modules.billing.models  # noqa: F401
import app.modules.hotels.models  # noqa: F401
import app.modules.operations.models  # noqa: F401
import app.modules.orders.models  # noqa: F401
import app.modules.realtime.models  # noqa: F401
import app.modules.reservations.models  # noqa: F401
import app.modules.stays.models  # noqa: F401
import app.rag.models  # noqa: F401
