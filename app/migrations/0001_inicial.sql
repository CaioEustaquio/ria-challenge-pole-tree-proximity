CREATE TABLE users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('ADMIN', 'OPERATOR', 'USER')),
    created_at    DATETIME NOT NULL,
    updated_at    DATETIME NOT NULL
);

-- Sessões de login. Guarda só o SHA-256 do token; o token fica no cookie.
CREATE TABLE sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at DATETIME NOT NULL,
    expires_at DATETIME NOT NULL
);
CREATE INDEX idx_sessions_user ON sessions (user_id);

CREATE TABLE tickets (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id              INTEGER NOT NULL REFERENCES users (id) ON DELETE RESTRICT,
    description          TEXT NOT NULL CHECK (length(trim(description)) > 0),
    image_path           TEXT NOT NULL,
    latitude             REAL NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude            REAL NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    location_accuracy    REAL CHECK (location_accuracy >= 0),
    location_captured_at DATETIME,
    status               TEXT NOT NULL DEFAULT 'OPEN'
        CHECK (status IN ('OPEN', 'IN_ANALYSIS', 'IN_PROGRESS', 'RESOLVED', 'CLOSED')),
    created_at           DATETIME NOT NULL,
    updated_at           DATETIME NOT NULL
);
CREATE INDEX idx_tickets_user ON tickets (user_id);
CREATE INDEX idx_tickets_status ON tickets (status);

CREATE TABLE ticket_analysis (
    id                        INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id                 INTEGER NOT NULL UNIQUE REFERENCES tickets (id) ON DELETE CASCADE,
    analysis_status           TEXT NOT NULL DEFAULT 'PENDING'
        CHECK (analysis_status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED')),
    risk_level                TEXT
        CHECK (risk_level IN ('LOW', 'MEDIUM', 'HIGH', 'UNDETERMINED')),
    tree_detected             BOOLEAN CHECK (tree_detected IN (0, 1)),
    pole_detected             BOOLEAN CHECK (pole_detected IN (0, 1)),
    wires_detected            BOOLEAN CHECK (wires_detected IN (0, 1)),
    proximity_status          TEXT
        CHECK (proximity_status IN ('NEAR', 'MODERATE', 'FAR', 'UNDETERMINED')),
    estimated_distance_meters REAL CHECK (estimated_distance_meters >= 0),
    -- Contornos da segmentação, usados para desenhar as máscaras na tela.
    detections                TEXT,
    -- Referência do mapa de profundidade no armazenamento de arquivos.
    depth_image_path          TEXT,
    -- Evita repetir para sempre uma análise que derruba o processo.
    attempts                  INTEGER NOT NULL DEFAULT 0,
    created_at                DATETIME NOT NULL,
    updated_at                DATETIME NOT NULL
);
CREATE INDEX idx_analysis_status ON ticket_analysis (analysis_status);
