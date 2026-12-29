from sqlalchemy import select

from api.auth import hasher
from api.settings import Settings
from guardrails.policy import Role
from tools.database import Account, database

DEMO_ACCOUNTS = {
    "hr-a@example.test": Role.HR,
    "hr-b@example.test": Role.HR,
    "accounting@example.test": Role.ACCOUNTING,
    "finance@example.test": Role.FINANCE,
    "operations@example.test": Role.OPERATIONS,
}


def main():
    settings = Settings()
    if settings.demo_password is None or len(settings.demo_password.get_secret_value()) < 12:
        raise SystemExit("DEMO_PASSWORD must contain at least 12 characters")
    with database(settings).begin() as db:
        for email, role in DEMO_ACCOUNTS.items():
            if not db.scalar(select(Account.id).where(Account.email == email)):
                db.add(
                    Account(
                        email=email,
                        role=role,
                        password_hash=hasher.hash(settings.demo_password.get_secret_value()),
                    )
                )


if __name__ == "__main__":
    main()
