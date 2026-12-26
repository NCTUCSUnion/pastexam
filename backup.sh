#!/bin/bash

# PastExam online backup script (services keep running)
# Usage: ./backup.sh
#        KEEP_BACKUPS=2 ./backup.sh   (then keep only the 2 newest backups)
#
# PostgreSQL is dumped with pg_dump, which reads a consistent snapshot while the database
# keeps serving requests. RustFS objects are exported over the S3 API as plain files, so the
# backup does not depend on the storage engine's on-disk format.

set -e

BACKUP_DIR="./backup"
DATE=$(date +%Y%m%d-%H%M%S)
STARTED_AT=$(date +%s)
COMPOSE_FILE="${COMPOSE_FILE:-docker/docker-compose.yml}"
RCLONE_IMAGE="rclone/rclone:1.75.1"

if [ -n "$KEEP_BACKUPS" ] && ! [[ "$KEEP_BACKUPS" =~ ^[1-9][0-9]*$ ]]; then
    echo "KEEP_BACKUPS must be a whole number of 1 or more"
    exit 1
fi

set -a
. docker/.env
set +a

mkdir -p $BACKUP_DIR

remove_backup() {
    rm -rf "$BACKUP_DIR/postgres-$1.dump" "$BACKUP_DIR/rustfs-$1.tar" "$BACKUP_DIR/rustfs-$1"
}

# A backup that stops halfway must not look like a usable one or fill the disk
trap 'echo "Backup failed; removing the unfinished files"; remove_backup "$DATE"' EXIT

echo "Starting online backup..."
echo "Backup time: $DATE"

# Dump the database before exporting objects, so every archive row in the dump has its object
echo "Backing up PostgreSQL database..."
docker compose -f $COMPOSE_FILE exec -T db pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > $BACKUP_DIR/postgres-$DATE.dump
echo "PostgreSQL backup completed"

echo "Backing up RustFS objects..."
RUSTFS_CONTAINER=$(docker inspect -f '{{.Name}}' $(docker compose -f $COMPOSE_FILE ps -q rustfs) | sed 's#^/##')
NETWORK=$(docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{end}}' $RUSTFS_CONTAINER)
docker run --rm --network $NETWORK --user "$(id -u):$(id -g)" \
    -v $(pwd)/$BACKUP_DIR:/backup \
    -e RCLONE_CONFIG_RUSTFS_TYPE=s3 \
    -e RCLONE_CONFIG_RUSTFS_PROVIDER=Other \
    -e RCLONE_CONFIG_RUSTFS_ENDPOINT=http://$RUSTFS_CONTAINER:9000 \
    -e RCLONE_CONFIG_RUSTFS_ACCESS_KEY_ID="$RUSTFS_ACCESS_KEY" \
    -e RCLONE_CONFIG_RUSTFS_SECRET_ACCESS_KEY="$RUSTFS_SECRET_KEY" \
    $RCLONE_IMAGE copy rustfs: /backup/rustfs-$DATE
tar cf $BACKUP_DIR/rustfs-$DATE.tar -C $BACKUP_DIR rustfs-$DATE
rm -rf $BACKUP_DIR/rustfs-$DATE
trap - EXIT
echo "RustFS backup completed"

# The admin page shows this time (backend/app/utils/system_checks.py)
docker compose -f $COMPOSE_FILE exec -T redis redis-cli SET backup:last_success "$STARTED_AT" > /dev/null \
    || echo "Warning: could not record the backup for the system status page"

# Only runs after the new backup succeeded. Incomplete ones do not count as kept.
if [ -n "$KEEP_BACKUPS" ]; then
    kept=0
    for old in $(ls $BACKUP_DIR | sed -nE 's/^(postgres|rustfs)-([0-9]{8}-[0-9]{6})(\.dump|\.tar)?$/\2/p' | sort -ru); do
        if [ "$kept" -ge "$KEEP_BACKUPS" ]; then
            echo "Removing old backup $old"
            remove_backup "$old"
        elif [ -f "$BACKUP_DIR/postgres-$old.dump" ] && [ -f "$BACKUP_DIR/rustfs-$old.tar" ]; then
            kept=$((kept + 1))
        fi
    done
fi

echo "All backups completed! Backup files located at: $BACKUP_DIR"
echo "Backup file list:"
ls -la $BACKUP_DIR/*$DATE*
