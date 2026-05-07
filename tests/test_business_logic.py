"""
Test script for business logic layer.
Tests NoteManager, TagManager, SearchEngine, VersionManager, and Services.
"""

import os
import sys
from pathlib import Path

# Set UTF-8 encoding for Windows console
if sys.platform == 'win32':
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from database import init_db_manager, NoteService, TagService, LinkService, VersionService
from core.note_manager import NoteManager
from core.tag_manager import TagManager
from core.search_engine import SearchEngine
from core.version_manager import VersionManager


def test_note_manager():
    """Test NoteManager functionality."""
    print("\n=== Testing NoteManager ===")

    manager = NoteManager()

    # Create note
    note = manager.create_note(
        title="Test Note",
        content="This is a test note with some content.",
        tags=["test", "demo"]
    )
    note_id = note.id
    print(f"✓ Created note: {note_id}")

    # Get note
    note = manager.get_note(note_id)
    print(f"✓ Retrieved note: {note.title}")

    # Update note
    manager.update_note(note_id, content="Updated content")
    updated = manager.get_note(note_id)
    print(f"✓ Updated note content: {updated.content[:20]}...")

    # List notes
    notes = manager.list_notes()
    print(f"✓ Listed {len(notes)} notes")

    return note_id


def test_tag_manager():
    """Test TagManager functionality."""
    print("\n=== Testing TagManager ===")

    manager = TagManager()

    # Get all tags
    tags = manager.list_tags()
    print(f"✓ Found {len(tags)} tags")

    # Get tag stats
    stats = manager.get_tag_stats()
    print(f"✓ Tag stats: {stats}")

    # Update tag
    if tags:
        tag = tags[0]
        old_name = tag.name
        new_name = f"{old_name}_renamed"
        manager.update_tag(tag.id, name=new_name, color="#FF0000")
        print(f"✓ Updated tag: {old_name} -> {new_name}")

        # Update back
        manager.update_tag(tag.id, name=old_name)
        print(f"✓ Renamed back: {new_name} -> {old_name}")


def test_search_engine(note_id):
    """Test SearchEngine functionality."""
    print("\n=== Testing SearchEngine ===")

    engine = SearchEngine()

    # Search by keyword
    results = engine.search("test")
    print(f"✓ Keyword search found {len(results)} results")

    # Search by tag
    results = engine.search_by_tag("test")
    print(f"✓ Tag search found {len(results)} results")

    # Get related notes
    related = engine.get_related_notes(note_id)
    print(f"✓ Found {len(related)} related notes")


def test_version_manager(note_id):
    """Test VersionManager functionality."""
    print("\n=== Testing VersionManager ===")

    manager = VersionManager()

    # Get versions
    versions = manager.get_versions(note_id)
    print(f"✓ Found {len(versions)} versions")

    if len(versions) >= 2:
        # Compare versions
        diff = manager.compare_versions(note_id, versions[0].version, versions[1].version)
        print(f"✓ Compared versions: {len(diff)} lines")

        # Restore version
        manager.restore_version(note_id, versions[0].version)
        print(f"✓ Restored to version {versions[0].version}")


def test_services():
    """Test service layer."""
    print("\n=== Testing Services ===")

    # Test NoteService
    note_service = NoteService()
    note_id = note_service.create_note(
        title="Service Test Note",
        content="Testing service layer"
    )
    print(f"✓ NoteService created note: {note_id}")

    note = note_service.get_note(note_id)
    print(f"✓ NoteService retrieved note: {note.title}")

    # Test TagService
    tag_service = TagService()
    tag_service.add_tag_to_note(note_id, "service-test")
    print(f"✓ TagService added tag to note")

    tags = tag_service.get_note_tags(note_id)
    print(f"✓ TagService found {len(tags)} tags")

    # Test LinkService
    link_service = LinkService()
    links = link_service.get_note_links(note_id)
    print(f"✓ LinkService found {len(links)} links")

    # Test VersionService
    version_service = VersionService()
    versions = version_service.get_note_versions(note_id)
    print(f"✓ VersionService found {len(versions)} versions")

    return note_id


def main():
    """Run all tests."""
    print("Starting Business Logic Tests...")

    # Initialize database
    db_path = "data/test_business.db"
    os.makedirs("data", exist_ok=True)

    # Remove old test database
    if os.path.exists(db_path):
        os.remove(db_path)

    init_db_manager(db_path)
    print(f"✓ Initialized database: {db_path}")

    try:
        # Run tests
        note_id = test_note_manager()
        test_tag_manager()
        test_search_engine(note_id)
        test_version_manager(note_id)
        test_services()

        print("\n" + "=" * 50)
        print("✓ All tests passed!")
        print("=" * 50)

    except Exception as e:
        print(f"\n✗ Test failed: {e}")
        import traceback
        traceback.print_exc()
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
