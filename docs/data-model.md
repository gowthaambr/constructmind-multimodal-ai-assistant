# Data model

The database stores `Project` → one `BuildingModel` → ordered `Level` records → `Room` records. Project metadata includes name, optional location and budget, currency, units, and timestamps. A model stores a schema version, metric units, JSON metadata, and an incrementing model version. Levels store elevation, height, and order. Rooms store positive length and width in metres, up to four perimeter walls (side, height, thickness, material), rectangular door/window openings attached to walls, an optional flat or gable roof (thickness, overhang, pitch, material), and persisted furniture items with type, dimensions, position, and color. Floor area is derived as `length_m * width_m`; it is never persisted separately.

The current schema begins at Alembic revision `0001_initial`; wall and roof storage is added in revision `0009_walls_and_roofs`, and furniture in `0010_room_furnishings`. SQLite is the default. Set `CONSTRUCTMIND_DATABASE_URL` to a compatible SQLAlchemy URL when using another database.

A `BoqItem` links a room to a description, supported quantity unit (`m2`), and explicit unit rate. Quantity and amount are derived at read time, so room changes automatically update the calculated area and cost. The demo seeds a clearly labeled sample flooring rate of ₹1,500/m².

`ChangeRecord` stores previewed, applied, rejected, and undo events with the before/after snapshots, model versions, area delta, optional cost delta, and timestamps. A preview does not mutate the room. Confirmed changes increment model version and an undo creates its own history record while marking the original record undone.

Schedule tasks and procurement items are project-scoped inputs. Tasks may declare an explicit `width_change_days_per_m` rule; without it schedule impact is unknown. Procurement lines may declare quantity per area, rate, and lead time; missing values remain unknown. Saved `ImpactReport` records capture the model/context versions, independent checks, derived quantities/costs, assumptions, unknowns, and evidence IDs.
