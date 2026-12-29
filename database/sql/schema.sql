-- Schéma SmartJob généré depuis les modèles SQLAlchemy (database/init_db.py --dump-sql)

DO $$ BEGIN CREATE TYPE application_status AS ENUM ('to_review','to_apply','sent','interview','rejected','accepted'); EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE IF NOT EXISTS agent_messages (
	id SERIAL NOT NULL,
	workflow_id VARCHAR(64),
	sender VARCHAR(100) NOT NULL,
	receiver VARCHAR(100) NOT NULL,
	performative VARCHAR(30) NOT NULL,
	conversation_id VARCHAR(100),
	ontology VARCHAR(80),
	action VARCHAR(80),
	summary TEXT NOT NULL,
	sent_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_agent_messages_workflow_id ON agent_messages (workflow_id);

CREATE TABLE IF NOT EXISTS app_settings (
	key VARCHAR(100) NOT NULL,
	value JSONB NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (key)
);


CREATE TABLE IF NOT EXISTS candidates (
	id SERIAL NOT NULL,
	full_name VARCHAR(200),
	email VARCHAR(200),
	phone VARCHAR(50),
	location VARCHAR(200),
	headline VARCHAR(300),
	summary TEXT,
	language VARCHAR(5),
	profile JSONB NOT NULL,
	raw_text TEXT,
	source_filename VARCHAR(300),
	source_path VARCHAR(500),
	extraction_method VARCHAR(30),
	is_active BOOLEAN NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_candidates_email ON candidates (email);

CREATE TABLE IF NOT EXISTS job_offers (
	id SERIAL NOT NULL,
	source VARCHAR(50) NOT NULL,
	external_id VARCHAR(200),
	title VARCHAR(300) NOT NULL,
	company VARCHAR(200),
	location VARCHAR(200),
	city VARCHAR(120),
	country VARCHAR(80),
	contract_type VARCHAR(50),
	remote BOOLEAN NOT NULL,
	description TEXT NOT NULL,
	requirements JSONB NOT NULL,
	skills JSONB NOT NULL,
	url VARCHAR(1000),
	salary VARCHAR(200),
	published_at TIMESTAMP WITH TIME ZONE,
	fingerprint VARCHAR(64) NOT NULL,
	is_favorite BOOLEAN NOT NULL,
	raw JSONB NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_job_fingerprint UNIQUE (fingerprint)
);

CREATE INDEX IF NOT EXISTS ix_job_offers_source ON job_offers (source);
CREATE INDEX IF NOT EXISTS ix_job_offers_company ON job_offers (company);

CREATE TABLE IF NOT EXISTS operation_logs (
	id SERIAL NOT NULL,
	actor VARCHAR(100) NOT NULL,
	action VARCHAR(100) NOT NULL,
	entity VARCHAR(60),
	entity_id VARCHAR(64),
	details JSONB NOT NULL,
	workflow_id VARCHAR(64),
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id)
);

CREATE INDEX IF NOT EXISTS ix_operation_logs_created_at ON operation_logs (created_at);
CREATE INDEX IF NOT EXISTS ix_operation_logs_workflow_id ON operation_logs (workflow_id);

CREATE TABLE IF NOT EXISTS generated_documents (
	id SERIAL NOT NULL,
	candidate_id INTEGER NOT NULL,
	job_id INTEGER,
	kind VARCHAR(20) NOT NULL,
	title VARCHAR(300) NOT NULL,
	content JSONB NOT NULL,
	text TEXT NOT NULL,
	files JSONB NOT NULL,
	status VARCHAR(20) NOT NULL,
	version INTEGER NOT NULL,
	generator VARCHAR(80),
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(candidate_id) REFERENCES candidates (id) ON DELETE CASCADE,
	FOREIGN KEY(job_id) REFERENCES job_offers (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS ix_generated_documents_candidate_id ON generated_documents (candidate_id);
CREATE INDEX IF NOT EXISTS ix_generated_documents_job_id ON generated_documents (job_id);

CREATE TABLE IF NOT EXISTS match_results (
	id SERIAL NOT NULL,
	candidate_id INTEGER NOT NULL,
	job_id INTEGER NOT NULL,
	score FLOAT NOT NULL,
	rank INTEGER,
	breakdown JSONB NOT NULL,
	matched_skills JSONB NOT NULL,
	missing_skills JSONB NOT NULL,
	explanation TEXT NOT NULL,
	workflow_id VARCHAR(64),
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_match_candidate_job UNIQUE (candidate_id, job_id),
	FOREIGN KEY(candidate_id) REFERENCES candidates (id) ON DELETE CASCADE,
	FOREIGN KEY(job_id) REFERENCES job_offers (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_match_results_job_id ON match_results (job_id);
CREATE INDEX IF NOT EXISTS ix_match_results_candidate_id ON match_results (candidate_id);
CREATE INDEX IF NOT EXISTS ix_match_results_score ON match_results (score);

CREATE TABLE IF NOT EXISTS search_criteria (
	id SERIAL NOT NULL,
	candidate_id INTEGER NOT NULL,
	name VARCHAR(120) NOT NULL,
	keywords JSONB NOT NULL,
	technologies JSONB NOT NULL,
	domain VARCHAR(120),
	countries JSONB NOT NULL,
	cities JSONB NOT NULL,
	companies JSONB NOT NULL,
	contract_types JSONB NOT NULL,
	remote_only BOOLEAN NOT NULL,
	max_age_days INTEGER,
	sources JSONB NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(candidate_id) REFERENCES candidates (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_search_criteria_candidate_id ON search_criteria (candidate_id);

CREATE TABLE IF NOT EXISTS workflow_runs (
	id VARCHAR(64) NOT NULL,
	kind VARCHAR(40) NOT NULL,
	candidate_id INTEGER,
	status VARCHAR(20) NOT NULL,
	current_step VARCHAR(60),
	steps JSONB NOT NULL,
	params JSONB NOT NULL,
	result JSONB NOT NULL,
	error TEXT,
	started_at TIMESTAMP WITH TIME ZONE NOT NULL,
	finished_at TIMESTAMP WITH TIME ZONE,
	PRIMARY KEY (id),
	FOREIGN KEY(candidate_id) REFERENCES candidates (id) ON DELETE SET NULL
);


CREATE TABLE IF NOT EXISTS applications (
	id SERIAL NOT NULL,
	candidate_id INTEGER NOT NULL,
	job_id INTEGER NOT NULL,
	status application_status NOT NULL,
	match_score FLOAT,
	cv_document_id INTEGER,
	letter_document_id INTEGER,
	notes TEXT NOT NULL,
	user_confirmed_at TIMESTAMP WITH TIME ZONE,
	submitted_at TIMESTAMP WITH TIME ZONE,
	submission_channel VARCHAR(100),
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_application_candidate_job UNIQUE (candidate_id, job_id),
	FOREIGN KEY(candidate_id) REFERENCES candidates (id) ON DELETE CASCADE,
	FOREIGN KEY(job_id) REFERENCES job_offers (id) ON DELETE CASCADE,
	FOREIGN KEY(cv_document_id) REFERENCES generated_documents (id) ON DELETE SET NULL,
	FOREIGN KEY(letter_document_id) REFERENCES generated_documents (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS ix_applications_job_id ON applications (job_id);
CREATE INDEX IF NOT EXISTS ix_applications_candidate_id ON applications (candidate_id);

CREATE TABLE IF NOT EXISTS application_events (
	id SERIAL NOT NULL,
	application_id INTEGER NOT NULL,
	from_status VARCHAR(20),
	to_status VARCHAR(20) NOT NULL,
	note TEXT NOT NULL,
	actor VARCHAR(80) NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(application_id) REFERENCES applications (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_application_events_application_id ON application_events (application_id);
