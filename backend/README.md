# pastexam API

The API runs as part of the development setup. Start it as the [main README](../README.md) describes; the API then answers under [http://localhost:8080/api](http://localhost:8080/api) and reloads when the code changes. The Swagger UI is turned off; the schema is at [/api/openapi.json](http://localhost:8080/api/openapi.json).

Run all commands below from the root of the repository.

## Updating the Database Schema

1. Update the models

   Edit `backend/app/models/models.py`:

   ```python
   # Example: add a new column
   class User(SQLModel, table=True):
      id: Optional[int] = Field(default=None, primary_key=True)
      name: str
      email: str
      # New column
      phone: Optional[str] = None  # Added column
   ```

2. Create a migration

   ```bash
   docker compose -f docker/docker-compose.dev.yml exec --user "$(id -u):$(id -g)" backend python migrate.py create "Add phone field to User table"
   ```

   `--user` makes the new file yours instead of root's.

3. Inspect the generated migration

   Check the new file under `backend/alembic/versions/` to ensure the diff is correct. The backend has already applied it, since it restarts when a file changes. To change the migration, undo it first and then edit the file; it is applied again when you save:

   ```bash
   docker compose -f docker/docker-compose.dev.yml exec backend python migrate.py downgrade -1
   ```

## Migration Management Commands

```bash
# Create a new migration
docker compose -f docker/docker-compose.dev.yml exec --user "$(id -u):$(id -g)" backend python migrate.py create "Your migration message"

# Apply all pending migrations
docker compose -f docker/docker-compose.dev.yml exec backend python migrate.py upgrade

# Show the current database revision
docker compose -f docker/docker-compose.dev.yml exec backend python migrate.py current

# Show migration history
docker compose -f docker/docker-compose.dev.yml exec backend python migrate.py history

# Downgrade to a specific revision (use with caution!)
docker compose -f docker/docker-compose.dev.yml exec backend python migrate.py downgrade <revision_id>
```
