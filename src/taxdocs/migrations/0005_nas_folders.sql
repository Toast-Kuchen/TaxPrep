-- Ordnerstruktur eines NAS-Verzeichnisses und die Auswahl, welche Ordner gescannt werden.
-- Es werden nur Ordner und Dateizahlen gespeichert, keine Dateien gelesen oder verändert.
CREATE TABLE nas_folders (
    root       TEXT NOT NULL,                     -- Startordner, wie er in den Datenquellen steht
    rel_path   TEXT NOT NULL,                     -- '' = Startordner selbst, sonst relativ dazu mit '/' als Trenner
    depth      INTEGER NOT NULL,                  -- 0 = Startordner
    file_count INTEGER NOT NULL DEFAULT 0,        -- Dateien direkt in diesem Ordner (ohne Unterordner)
    selected   INTEGER NOT NULL DEFAULT 0 CHECK (selected IN (0, 1)),
    read_at    TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (root, rel_path)
) WITHOUT ROWID;
