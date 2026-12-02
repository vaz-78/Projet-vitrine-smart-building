\getenv mdp POSTGRES_PASSWORD_FASTAPI

CREATE ROLE fastapi_reader LOGIN PASSWORD :'mdp';
GRANT CONNECT ON DATABASE building_twin TO fastapi_reader;
GRANT USAGE ON SCHEMA public TO fastapi_reader;
GRANT SELECT ON TABLE measurements TO fastapi_reader;