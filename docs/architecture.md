# Architecture

FastAPI validates requests with Pydantic and persists the canonical project model through SQLAlchemy. SQLite is the default local database; Alembic owns schema changes and runs before the demo fixture is seeded. The model hierarchy is project → building model → levels → rooms. The room's 3D scene is a frontend rendering of stored canonical dimensions.

The demo width endpoint updates the database and returns a deterministic before/after area delta. Area is calculated as length × width. A BOQ line carries an explicit rate; its quantity is derived from the linked room, and amount is quantity × rate. The seeded ₹1,500/m² demo rate is sample data. The app does not currently have audit history, undo, authentication, or multi-user concurrency controls. The frontend uses React Three Fiber to render model geometry, and no LLM is needed for these deterministic operations.

Schedule and procurement impact calculations use only explicitly stored rules and inputs. Reports are produced by a separate verification/reporting service that recomputes room areas and BOQ amounts from persisted source values. Missing rates, schedule mappings, or lead times are returned as unknown; the report does not infer them.
