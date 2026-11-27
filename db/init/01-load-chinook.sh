#!/bin/sh
# runs once, on first start of an empty data volume (postgres image init hook).
# the chinook script begins with DROP DATABASE / CREATE DATABASE / \c, but the container has
# already created and connected to $POSTGRES_DB, so those three lines are removed on the way in.
set -eu

grep -v -E '^(DROP|CREATE) DATABASE|^\\c ' /seed/chinook.sql \
  | psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB"
