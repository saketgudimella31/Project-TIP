from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import Role
from app.core.exceptions import PermissionDeniedError
from app.db.models.user import User
from app.schemas.identity import Identity


class IdentityRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def ensure(self, identity: Identity) -> User:
        user = await self.session.get(User, identity.id)
        if user is None:
            try:
                async with self.session.begin_nested():
                    user = User(
                        id=identity.id,
                        identity_provider=identity.authentication_mode,
                        external_subject=identity.subject,
                        display_name=identity.display_name,
                        role=next((role for role in Role if role in identity.roles), Role.VIEWER),
                    )
                    self.session.add(user)
                    await self.session.flush()
            except IntegrityError:
                user = await self.session.get(User, identity.id)
        if (
            user is None
            or user.archived
            or not user.is_active
            or user.identity_provider != identity.authentication_mode
            or user.external_subject != identity.subject
        ):
            raise PermissionDeniedError()
        return user
