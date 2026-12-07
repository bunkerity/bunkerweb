.PHONY: lint unit unit-sql unit-all prove docs

lint:
	@luacheck -q ./lib

unit:
	busted --exclude-tags=noci --coverage

# the mysql and postgres tests (see dev/services.sh)
unit-sql:
	busted --tags=mysql,postgres --coverage

unit-all:
	busted --coverage

prove:
	TEST_NGINX_SERVROOT=$${TEST_NGINX_SERVROOT:-/tmp/servroot} prove

docs:
	ldoc .
