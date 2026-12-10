"""venue event mode

Revision ID: 0017
Revises: 0016
"""
from alembic import op
import sqlalchemy as sa
import signmaster.models


revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('venue_display_links',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('kind', sa.String(length=12), nullable=False),
    sa.Column('target_id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=200), nullable=False),
    sa.Column('created_by', sa.String(length=200), nullable=True),
    sa.Column('created_at', signmaster.models.TZDateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', signmaster.models.TZDateTime(timezone=True), nullable=True),
    sa.Column('last_used_at', signmaster.models.TZDateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('venue_display_links', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_venue_display_links_token_hash'), ['token_hash'], unique=True)

    op.create_table('venue_levels',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('site_id', sa.Integer(), nullable=False),
    sa.Column('label', sa.String(length=80), nullable=False),
    sa.Column('order', sa.Integer(), nullable=False),
    sa.Column('created_at', signmaster.models.TZDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['site_id'], ['sites.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('venue_levels', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_venue_levels_site_id'), ['site_id'], unique=False)

    op.create_table('venue_backgrounds',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('kind', sa.String(length=10), nullable=False),
    sa.Column('media_id', sa.Integer(), nullable=True),
    sa.Column('value', sa.String(length=300), nullable=True),
    sa.Column('created_at', signmaster.models.TZDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['media_id'], ['media_assets.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('venue_locations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('site_id', sa.Integer(), nullable=False),
    sa.Column('level_id', sa.Integer(), nullable=True),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('x', sa.Float(), nullable=True),
    sa.Column('y', sa.Float(), nullable=True),
    sa.Column('facing_deg', sa.Float(), nullable=True),
    sa.Column('lift_arrow', sa.String(length=12), nullable=True),
    sa.Column('stairs_arrow', sa.String(length=12), nullable=True),
    sa.Column('accessible_only', sa.Boolean(), nullable=False),
    sa.Column('created_at', signmaster.models.TZDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['level_id'], ['venue_levels.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['site_id'], ['sites.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('venue_locations', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_venue_locations_site_id'), ['site_id'], unique=False)

    op.create_table('venue_bookings',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('site_id', sa.Integer(), nullable=False),
    sa.Column('client_name', sa.String(length=200), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=True),
    sa.Column('logo_media_id', sa.Integer(), nullable=True),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('start_time', sa.String(length=5), nullable=False),
    sa.Column('end_time', sa.String(length=5), nullable=False),
    sa.Column('show_before_min', sa.Integer(), nullable=True),
    sa.Column('hide_after_min', sa.Integer(), nullable=True),
    sa.Column('background_id', sa.Integer(), nullable=True),
    sa.Column('status', sa.String(length=12), nullable=False),
    sa.Column('source', sa.String(length=40), nullable=True),
    sa.Column('external_id', sa.String(length=300), nullable=True),
    sa.Column('deleted_at', signmaster.models.TZDateTime(timezone=True), nullable=True),
    sa.Column('created_by', sa.String(length=200), nullable=True),
    sa.Column('created_at', signmaster.models.TZDateTime(timezone=True), nullable=False),
    sa.Column('updated_at', signmaster.models.TZDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['background_id'], ['venue_backgrounds.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['logo_media_id'], ['media_assets.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['site_id'], ['sites.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('venue_bookings', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_venue_bookings_day'), ['day'], unique=False)
        batch_op.create_index(batch_op.f('ix_venue_bookings_external_id'), ['external_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_venue_bookings_site_id'), ['site_id'], unique=False)

    op.create_table('venue_rooms',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('site_id', sa.Integer(), nullable=False),
    sa.Column('level_id', sa.Integer(), nullable=True),
    sa.Column('name', sa.String(length=120), nullable=False),
    sa.Column('capacity', sa.Integer(), nullable=True),
    sa.Column('x', sa.Float(), nullable=True),
    sa.Column('y', sa.Float(), nullable=True),
    sa.Column('background_id', sa.Integer(), nullable=True),
    sa.Column('closed', sa.Boolean(), nullable=False),
    sa.Column('deleted_at', signmaster.models.TZDateTime(timezone=True), nullable=True),
    sa.Column('created_at', signmaster.models.TZDateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['background_id'], ['venue_backgrounds.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['level_id'], ['venue_levels.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['site_id'], ['sites.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('venue_rooms', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_venue_rooms_site_id'), ['site_id'], unique=False)

    op.create_table('venue_booking_rooms',
    sa.Column('booking_id', sa.Integer(), nullable=False),
    sa.Column('room_id', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['booking_id'], ['venue_bookings.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['room_id'], ['venue_rooms.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('booking_id', 'room_id')
    )
    op.create_table('venue_routes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('location_id', sa.Integer(), nullable=False),
    sa.Column('room_id', sa.Integer(), nullable=False),
    sa.Column('arrow', sa.String(length=12), nullable=False),
    sa.Column('via', sa.String(length=8), nullable=False),
    sa.Column('target_level_id', sa.Integer(), nullable=True),
    sa.Column('note', sa.String(length=200), nullable=True),
    sa.ForeignKeyConstraint(['location_id'], ['venue_locations.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['room_id'], ['venue_rooms.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['target_level_id'], ['venue_levels.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('location_id', 'room_id', name='uq_venue_route')
    )
    with op.batch_alter_table('venue_routes', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_venue_routes_location_id'), ['location_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_venue_routes_room_id'), ['room_id'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('venue_routes', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_venue_routes_room_id'))
        batch_op.drop_index(batch_op.f('ix_venue_routes_location_id'))

    op.drop_table('venue_routes')
    op.drop_table('venue_booking_rooms')
    with op.batch_alter_table('venue_rooms', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_venue_rooms_site_id'))

    op.drop_table('venue_rooms')
    with op.batch_alter_table('venue_bookings', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_venue_bookings_site_id'))
        batch_op.drop_index(batch_op.f('ix_venue_bookings_external_id'))
        batch_op.drop_index(batch_op.f('ix_venue_bookings_day'))

    op.drop_table('venue_bookings')
    with op.batch_alter_table('venue_locations', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_venue_locations_site_id'))

    op.drop_table('venue_locations')
    op.drop_table('venue_backgrounds')
    with op.batch_alter_table('venue_levels', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_venue_levels_site_id'))

    op.drop_table('venue_levels')
    with op.batch_alter_table('venue_display_links', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_venue_display_links_token_hash'))

    op.drop_table('venue_display_links')
