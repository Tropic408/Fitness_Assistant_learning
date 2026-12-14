from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        #ix:index索引
        "ix":"ix_%(column_0_label)s",
        #uq:unique唯一约束
        "uq":"uq_%(table_name)s_%(column_0_name)s",
        #ck:check检查约束
        "ck":"ck_%(table_name)s_%(constraint_name)s",
        #fk:foreign key外键约束
        "fk":"fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        #pk:primary key主键约束
        "pk":"pk_%(table_name)s"
    })
