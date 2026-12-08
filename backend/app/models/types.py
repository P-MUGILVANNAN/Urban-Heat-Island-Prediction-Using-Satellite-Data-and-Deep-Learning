from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator
from geoalchemy2 import Geometry


class PostGISGeometry(TypeDecorator):
    """Uses PostGIS Geometry on PostgreSQL and WKT Text on SQLite."""

    impl = Text
    cache_ok = True

    def __init__(self, geometry_type: str = "GEOMETRY", srid: int = 4326):
        super().__init__()
        self.geometry_type = geometry_type
        self.srid = srid

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Geometry(geometry_type=self.geometry_type, srid=self.srid))
        return dialect.type_descriptor(Text())
