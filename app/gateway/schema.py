import logging

import strawberry
from strawberry.schema.config import StrawberryConfig

from app.gateway.resolvers.mutations import Mutation
from app.gateway.resolvers.queries import Query
from app.gateway.scalars import SCALAR_MAP


class SafeSchema(strawberry.Schema):
    def process_errors(self, errors, execution_context=None):
        for error in errors:
            if not error.extensions:
                error.extensions = {"code": "INVALID_INPUT"}
        # GraphQL source may contain passwords or JWTs; never log the request body.
        for error in errors:
            logging.getLogger(__name__).warning(
                "GraphQL request rejected: code=%s path=%s", error.extensions.get("code"), error.path
            )


schema = SafeSchema(query=Query, mutation=Mutation, config=StrawberryConfig(scalar_map=SCALAR_MAP))
