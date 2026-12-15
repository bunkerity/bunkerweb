The Backup plugin provides an automated backup solution to protect your BunkerWeb data. This feature ensures the safety and availability of your important database by creating regular backups according to your preferred schedule. Backups are stored in a designated location and can be easily managed through both automated processes and manual commands.

**How it works:**

1. Your database is automatically backed up according to the schedule you set (daily, weekly, or monthly).
2. Backups are stored in a specified directory on your system.
3. Old backups are automatically rotated based on your retention settings.
4. You can manually create backups, list existing backups, or restore from a backup at any time.
5. Before any restore operation, the current state is automatically backed up as a safety measure.

### How to Use

Follow these steps to configure and use the Backup feature:

1. **Enable the feature:** The backup feature is enabled by default. If needed, you can control this with the `USE_BACKUP` setting.
2. **Configure backup schedule:** Choose how often backups should occur by setting the `BACKUP_SCHEDULE` parameter.
3. **Set retention policy:** Specify how many backups to keep using the `BACKUP_ROTATION` setting. Which ones are kept is decided by `BACKUP_ROTATION_STRATEGY`, `hanoi` by default.
4. **Define storage location:** Choose where backups will be stored using the `BACKUP_DIRECTORY` setting.
5. **Use CLI commands:** Manage backups manually with the `bwcli plugin backup` commands when needed.

### Configuration Settings

| Setting            | Default                      | Context | Multiple | Description                                                                                                               |
| ------------------ | ---------------------------- | ------- | -------- | ------------------------------------------------------------------------------------------------------------------------- |
| `USE_BACKUP`       | `yes`                        | global  | no       | **Enable Backup:** Set to `yes` to enable automatic backups.                                                              |
| `BACKUP_SCHEDULE`  | `daily`                      | global  | no       | **Backup Frequency:** How often to perform backups. Options: `daily`, `weekly`, or `monthly`.                             |
| `BACKUP_ROTATION`  | `7`                          | global  | no       | **Backup Retention:** The number of backup files to keep. Older backups beyond this number will be automatically deleted. |
| `BACKUP_ROTATION_STRATEGY` | `hanoi`              | global  | no       | **Rotation Strategy:** How backups are picked for deletion once the limit is reached. `hanoi` keeps a Tower of Hanoi ladder — fine near the present, exponentially coarser further back; `fifo` keeps the most recent ones. Both keep the same number of files. |
| `BACKUP_DIRECTORY` | `/var/lib/bunkerweb/backups` | global  | no       | **Backup Location:** The directory where backup files will be stored.                                                     |

### Command Line Interface

The Backup plugin provides several CLI commands to manage your backups:

```bash
# List all available backups
bwcli plugin backup list

# Create a manual backup
bwcli plugin backup save

# Create a backup in a custom location
bwcli plugin backup save --directory /path/to/custom/location

# Restore from the most recent backup
bwcli plugin backup restore

# Restore from a specific backup file
bwcli plugin backup restore /path/to/backup/backup-sqlite-2023-08-15_12-34-56.zip
```

!!! tip "Safety First"
    Before any restore operation, the Backup plugin automatically creates a backup of your current database state in a temporary location. This provides an extra safeguard in case you need to revert the restore operation. The path of that safety dump is logged. A restore that fails leaves SQLite and PostgreSQL as they were: with SQLite the dump is imported into a private copy first and replaces the database only when the import succeeds, and with PostgreSQL the tables are dropped inside the restore transaction, which rolls back on failure. MariaDB and MySQL cannot roll back a drop: the database is cleared, then the safety dump is replayed, and that replay can fail too, which leaves the database incomplete. A run of the backup job that only prunes archives older than `BACKUP_ROTATION` refreshes the backup list and keeps the date of the last backup.

!!! warning "Database Compatibility"
    The Backup plugin supports SQLite, MySQL/MariaDB, and PostgreSQL databases. Oracle databases are not currently supported for backup and restore operations.

    A backup can only be restored into the same database engine it was taken from — the engine is part of the file name (`backup-mariadb-…`), and a restore into a different one is refused before anything is touched. If you migrated between engines, both sets of backups stay in the directory: `restore` without an argument takes the most recent file of any engine, so pass the path explicitly to restore an older backup of your current one.

    Before clearing any table, restore checks the engine tag (MariaDB and MySQL are distinct), the expected SQL member and the integrity of every archive member. Missing, renamed or damaged archives, and an SQL member with no statement the engine would run in it (only comments), are refused without changing the database.

### Controlled Downgrade

Going back to an older BunkerWeb release is **not** the reverse of an upgrade. Some 1.7 tables have
nowhere to go in 1.6.x, and on some database engines the migration cannot be replayed backwards at
all. Three commands make that decidable instead of a gamble, and only the last of them changes
anything:

```bash
# 1. Can this installation go back? Read-only: no schema, no data, no database is created.
bwcli plugin backup preflight 1.6.14

# 2. Hold the writers still. Foreground: it keeps holding until you stop it with Ctrl-C.
bwcli plugin backup quiesce 1.6.14

# 3. In another shell, while step 2 is holding: report what would happen, then do it.
bwcli plugin backup downgrade 1.6.14
bwcli plugin backup downgrade 1.6.14 --execute
```

Whether a version pair can be downgraded in place is read from a **compatibility manifest** shipped
with the release (`downgrade-manifest.json`, overridable with `DOWNGRADE_MANIFEST`); it is never
guessed from the version number. For 1.7.0 back to 1.6.14 the manifest records, from measured
upgrade/downgrade runs on real databases:

| Engine | Downgrade in place | Why |
| ------ | ------------------ | --- |
| SQLite | ✅ tested | The schema comes back exactly as 1.6.14 declares it, with no baseline row lost. |
| PostgreSQL | ✅ tested | Same, plus two unused enum types left behind that 1.6.14 never looks at. |
| MariaDB | ❌ restore from backup | The migration aborts partway (error 1553, on an index a foreign key needs) and leaves a hybrid schema. |
| MySQL | ❌ restore from backup | Same abort, error 1553, measured on MySQL 8 too. |

A freshly installed 1.7 has no Alembic revision stamped — only an upgrade stamps one — so on such an
installation the preflight reports ⚠️ *No Alembic revision is stamped*. That is a warning, not a refusal:
the in-place path needs the stamp to know which migrations ran, restoring from a backup does not, and it
stays available.

!!! danger "An in-place downgrade destroys 1.7-only data"
    Every centrally stored certificate, every attachable resource (redirects, upstream pools,
    workflows, resource groups), all request metrics and the threat map, every registered passkey,
    and every stored instance credential — enrolled instances have to be re-registered afterwards.
    Bans are the one exception: the `sync-bans` job relearns them, losing only their remaining
    durations. The preflight counts the tables it can count — including resource groups you built
    yourself, but not the ones BunkerWeb ships — and refuses while any of them still holds
    something. What it cannot count it reads out instead, right before the confirmation prompt:
    the columns dropped from tables that survive, and the data excluded because it is never empty
    (request metrics, UI preferences). Read that list; nothing refuses on your behalf for it.

    Individual setting drafts (values saved as drafts in the RAW editor) are refused rather than lost:
    1.6.14 has no draft flag and would apply them, so its migration refuses while any exists, and the
    preflight refuses first. Activate or delete them before going back, or target 1.6.15, which keeps them.

    Two more things are answered with *restore from a backup* instead of an in-place downgrade, because no
    earlier release can read them: plugins installed from `EXTERNAL_PLUGIN_URLS` (they carry the `download`
    method, a label 1.6.x does not know) and plugin archives, plugin pages or job caches stored in chunks
    (the `bw_blob_chunks` table: on MySQL and MariaDB when they are larger than one statement can carry, and
    on every engine in the rare case where their content begins with the bytes BunkerWeb uses to flag a
    chunked value). The preflight refuses while either exists and no conversion is offered.

!!! tip "Every failure leaves something startable"
    `downgrade --execute` refuses unless a quiescence hold is in place for that same target, the
    preflight it re-runs itself comes back clean, and the manifest marks the pair as tested. That re-run
    reads the primary — the database it is about to migrate — even when `DATABASE_URI_READONLY` points at a
    read-only replica, so a replica that lags cannot answer for rows the downgrade would destroy. It then
    takes its own backup immediately before migrating, and restores it if anything goes wrong — so a
    failed downgrade puts you back where you started rather than on a half-migrated schema. In the rare
    case where the rollback itself cannot land, it stops and reports `manual_recovery_required`, naming
    the backup file and the exact `bwcli plugin backup restore` command to finish by hand.

### Example Configurations

=== "Daily Backups with 7-File Retention"

    Default configuration: daily backups, 7 files kept, spread by the Tower of Hanoi ladder.

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "7"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Daily Backups, Last 7 Days (FIFO)"

    The previous default: the 7 most recent files and nothing older.

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "7"
    BACKUP_ROTATION_STRATEGY: "fifo"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Weekly Backups with Extended Retention"

    Configuration for less frequent backups with longer retention:

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "weekly"
    BACKUP_ROTATION: "12"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Daily Backups with Deeper Retention"

    24 files spread out by the default ladder instead of covering only the last 24 days. The most
    recent backups are kept at full granularity and older ones are thinned exponentially, so the
    oldest restore point moves further back every time the install doubles in age — a problem
    noticed late is still recoverable:

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "daily"
    BACKUP_ROTATION: "24"
    BACKUP_DIRECTORY: "/var/lib/bunkerweb/backups"
    ```

=== "Monthly Backups to Custom Location"

    Configuration for monthly backups stored in a custom location:

    ```yaml
    USE_BACKUP: "yes"
    BACKUP_SCHEDULE: "monthly"
    BACKUP_ROTATION: "24"
    BACKUP_DIRECTORY: "/mnt/backup-drive/bunkerweb-backups"
    ```

!!! info "Which backups are kept"
    `hanoi` is the default. Both strategies delete the same **number** of files — `hanoi` never
    removes more backups than `fifo` would — but they do not delete the same ones, and the
    difference is not only at the old end. The ladder buys its depth by thinning the recent window
    too: with a daily schedule at the default `BACKUP_ROTATION: "7"`, an established archive keeps
    one backup from each of roughly the last 1, 2, 4, 8, 16 and 32-day windows — ages of about
    0, 1, 2–3, 4–7, 8–15, 16–31 and 32–63 days, the exact ages depending on where the current day
    falls on the ladder's fixed grid — where `fifo` keeps the last 7 days. **Three or four of the
    last seven days are given up** in exchange for those older restore points.
    The most recent backup is always kept; with one backup per day and `BACKUP_ROTATION` of at
    least 2, so are the two most recent days. The trade is milder the larger `BACKUP_ROTATION` is —
    at `"24"` roughly the last three weeks stay contiguous, a span that shrinks slowly as the
    archive ages.

    **Several backups in the same day count as one restore point, and the extras are the first
    files a rotation gives up** — ahead of anything older. Only the newest backup of each day
    survives once the file budget is spent. So a manual save taken before a risky change is safe
    only until the next backup of that same day, and by becoming that day's newest it displaces the
    day's scheduled backup, which is then the one deleted. Under `fifo` you would have kept both.

    Nothing already on disk is deleted by the upgrade itself — the change takes effect at the next
    rotation. Set `BACKUP_ROTATION_STRATEGY: "fifo"` for the previous behaviour. Every deletion is
    logged with the reason it was picked.

!!! info "How the ladder is built"
    The ladder counts in **periods**, and a period is one `BACKUP_SCHEDULE`: one day for `daily`,
    seven for `weekly`, twenty-eight (four weeks, not a calendar month) for `monthly`. Every backup
    taken inside one period is the same restore point, and the newest of them is the one that
    represents it.

    `BACKUP_ROTATION` is both the file budget and the depth of the ladder: it builds
    `BACKUP_ROTATION - 1` levels, level `k` cutting the timeline into fixed blocks of `2^k` periods
    and keeping the oldest backup of its two most recent non-empty blocks, with the newest backup
    always pinned on top. Each level costs at most one file more than the one below it, so the
    whole ladder fits in the budget — while its reach doubles at every level. Its deepest blocks are
    `2^(BACKUP_ROTATION - 2)` periods wide, so on a daily schedule the oldest restore point sits
    between **32 and 63 days** back at the default `BACKUP_ROTATION: "7"`, and between **1024 and
    2047 days** at `"12"` — the number of files grows linearly, the depth exponentially. `fifo` at
    the same budget never reaches further back than `BACKUP_ROTATION` periods.

    The blocks sit on an absolute grid rather than on windows measured back from today, which is
    what makes a deletion safe: a backup the ladder lets go can never be wanted again, so the deep
    levels do not empty out over time. It also means the ladder **fills in as the archive ages** —
    reaching level `k` takes `2^k` periods, so a young install keeps everything it has and the deep
    restore points appear as it gets older. Until then the unspent budget goes to the most recent
    backups, at full granularity.

!!! info "How backups are dated"
    Rotation reads the timestamp in each archive's name. An archive whose name does not carry a
    usable one — a file copied in by hand, or renamed — is dated by its modification time instead,
    under both strategies.
