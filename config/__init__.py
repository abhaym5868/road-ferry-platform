"""Road Ferry Django project package."""

try:
    import pymysql

    pymysql.install_as_MySQLdb()
except ImportError:
    # PyMySQL is required for MySQL deployments; optional only when running
    # isolated SQLite-based unit tests without the MySQL driver installed.
    pass
