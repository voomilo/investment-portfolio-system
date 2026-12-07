from sqlalchemy import select

from app.common.repository import WriteRepository
from app.services.accounts.models import BrokerProfile, InvestorProfile, OutboxEvent, Role, User, UserSession


class AccountsRepository(WriteRepository):
    event_model = OutboxEvent

    def __init__(self, session):
        self.session = session

    def session_by_hash(self, token_hash):
        return self.session.scalar(
            select(UserSession)
            .where(UserSession.token_hash == token_hash)
            .execution_options(populate_existing=True)
        )

    def user(self, user_id):
        return self.session.get(User, user_id, populate_existing=True)

    def role(self, role_id):
        return self.session.get(Role, role_id).code

    def profile(self, user_id, broker=False):
        model = BrokerProfile if broker else InvestorProfile
        return self.session.scalar(select(model).where(model.user_id == user_id))

    def users(self, filter):
        stmt = select(User).join(Role)
        if filter and filter.role:
            stmt = stmt.where(Role.code == filter.role)
        if filter and filter.status:
            stmt = stmt.where(User.status == filter.status)
        return list(self.session.scalars(stmt.order_by(User.name, User.user_id)))

    def investor_users(self, investor_ids):
        return dict(
            self.session.execute(
                select(InvestorProfile.investor_id, InvestorProfile.user_id).where(
                    InvestorProfile.investor_id.in_(investor_ids)
                )
            ).all()
        )

    def by_contact(self, contact):
        return self.session.scalar(
            select(User).where(User.contact == contact).execution_options(populate_existing=True)
        )

    def role_by_code(self, code):
        return self.session.scalar(select(Role).where(Role.code == code))

    def lock_user(self, uid):
        return self.session.scalar(
            select(User)
            .where(User.user_id == uid)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

    def revoke_sessions(self, uid, now):
        from sqlalchemy import update

        self.session.execute(
            update(UserSession)
            .where(UserSession.user_id == uid, UserSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    def session_count(self, uid):
        from sqlalchemy import func

        return self.session.scalar(
            select(func.count()).select_from(UserSession).where(UserSession.user_id == uid)
        )

    def session_ids(self, user_id):
        return list(
            self.session.scalars(
                select(UserSession.session_id).where(
                    UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
                )
            )
        )
