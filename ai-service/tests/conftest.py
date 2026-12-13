import os

# Tests never touch the dev database. Must be set before app modules read the environment.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql://opspilot:opspilot@localhost:5432/opspilot_test")
os.environ["INTERNAL_API_TOKEN"] = "test-internal-token"
