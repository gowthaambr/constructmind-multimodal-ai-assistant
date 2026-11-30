import io
import pytest
import pymupdf
from openpyxl import Workbook
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import Base, get_db
from app.main import app
from app.models.entities import BoqItem, BuildingModel, Level, Project, Room


@pytest.fixture
def client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with TestSession() as db:
        project = Project(id="demo-project", name="ConstructMind Demo", currency="INR", units="metric")
        model = BuildingModel(id="model-demo", project=project, version=1, schema_version="1.0", units="metric", metadata_json={})
        level = Level(id="ground-floor", building_model=model, name="Ground Floor", elevation_m=0, height_m=3, order=0)
        level.rooms.append(Room(id="living-room", name="Living Room", length_m=5, width_m=4))
        project.boq_items.append(BoqItem(id="demo-flooring", room_id="living-room", description="Living Room floor finish", unit="m2", unit_rate=1500))
        db.add(project)
        db.commit()

    def override_get_db():
        with TestSession() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


def test_health(client):
    assert client.get('/health').json() == {'status': 'ok'}


def test_preview_apply_history_and_undo(client):
    initial = client.get('/api/project').json()['room']
    assert initial['area_m2'] == 20
    preview = client.post('/api/projects/demo-project/changes/preview', json={'room_id': 'living-room', 'width_m': 7})
    assert preview.status_code == 201
    change = preview.json()
    assert change['status'] == 'previewed'
    assert change['before']['area_m2'] == 20
    assert change['after']['area_m2'] == 35
    assert change['area_delta_m2'] == 15
    assert change['cost_delta'] == 22500
    assert client.get('/api/project').json()['room']['area_m2'] == 20
    assert client.post(f"/api/projects/demo-project/changes/{change['id']}/apply", json={'confirmed': False}).status_code == 400
    applied = client.post(f"/api/projects/demo-project/changes/{change['id']}/apply", json={'confirmed': True}).json()
    assert applied['status'] == 'applied'
    assert applied['model_version_after'] == 2
    assert client.get('/api/project').json()['room']['area_m2'] == 35
    report_response = client.post('/api/projects/demo-project/reports', json={'change_id': change['id']})
    assert report_response.status_code == 201
    report = report_response.json()
    assert report['rooms'][0]['area_m2'] == 35
    assert report['change']['area_delta_m2'] == 15
    assert report['change']['cost_delta'] == 22500
    assert report['verification']['status'] == 'pass'
    assert any(item['type'] == 'change_record' and item['id'] == change['id'] for item in report['evidence'])
    saved_report = client.get(f"/api/projects/demo-project/reports/{report['id']}").json()
    assert saved_report['boq'][0]['amount'] == 52500
    assert saved_report['actual_spend']['status'] == 'not_recorded'
    pdf_response = client.get(f"/api/projects/demo-project/reports/{report['id']}/download")
    assert pdf_response.status_code == 200
    assert pdf_response.headers['content-type'] == 'application/pdf'
    assert 'filename="ConstructMind-project-report.pdf"' in pdf_response.headers['content-disposition']
    with pymupdf.open(stream=pdf_response.content, filetype='pdf') as pdf:
        report_text = "\n".join(page.get_text() for page in pdf)
    assert 'BUILD SCOPE & MATERIALS' in report_text
    assert 'BILL OF QUANTITIES & PRICING' in report_text
    assert 'Actual spend' in report_text
    assert 'INR 52,500.00' in report_text
    undo = client.post(f"/api/projects/demo-project/changes/{change['id']}/undo").json()
    assert undo['action'] == 'undo'
    assert undo['before']['area_m2'] == 35
    assert undo['after']['area_m2'] == 20
    assert undo['cost_delta'] == -22500
    assert client.get('/api/project').json()['room']['area_m2'] == 20
    history = client.get('/api/projects/demo-project/changes').json()
    assert [record['status'] for record in history] == ['undone', 'applied']
    assert client.post(f"/api/projects/demo-project/changes/{change['id']}/undo").status_code == 409


def test_stale_preview_and_rejection(client):
    preview = client.post('/api/projects/demo-project/changes/preview', json={'room_id': 'living-room', 'width_m': 7}).json()
    stale = client.post('/api/projects/demo-project/changes/preview', json={'room_id': 'living-room', 'width_m': 6}).json()
    assert client.post(f"/api/projects/demo-project/changes/{preview['id']}/apply", json={'confirmed': True}).status_code == 200
    assert client.post(f"/api/projects/demo-project/changes/{stale['id']}/apply", json={'confirmed': True}).status_code == 409
    other = client.post('/api/projects/demo-project/changes/preview', json={'room_id': 'living-room', 'width_m': 8}).json()
    assert client.post(f"/api/projects/demo-project/changes/{other['id']}/reject").json()['status'] == 'rejected'
    assert client.post(f"/api/projects/demo-project/changes/{other['id']}/apply", json={'confirmed': True}).status_code == 409


def test_project_model_and_boq_crud(client):
    payload = {
        'name': 'Office', 'location': 'Pune', 'currency': 'INR', 'budget': 4500000,
        'model': {'schema_version': '1.0', 'units': 'metric', 'levels': [{
            'id': 'level-1', 'name': 'Ground Floor', 'rooms': [
                {'id': 'room-1', 'name': 'Studio', 'length_m': 5, 'width_m': 4}
            ]
        }]}
    }
    created = client.post('/api/projects', json=payload)
    assert created.status_code == 201
    project = created.json()
    assert project['model']['levels'][0]['rooms'][0]['area_m2'] == 20
    model_update = client.put(f"/api/projects/{project['id']}/model", json={
        'levels': [{'id': 'level-1', 'name': 'Ground Floor', 'rooms': [
            {'id': 'room-1', 'name': 'Studio', 'length_m': 5, 'width_m': 7}
        ]}]
    })
    assert model_update.json()['version'] == 2
    assert client.get(f"/api/projects/{project['id']}/model").json()['levels'][0]['rooms'][0]['area_m2'] == 35
    assert client.patch(f"/api/projects/{project['id']}", json={'budget': 5000000}).json()['budget'] == 5000000
    boq = client.post(f"/api/projects/{project['id']}/boq", json={'room_id': 'room-1', 'description': 'Marble floor', 'unit': 'm2', 'unit_rate': 2400})
    assert boq.status_code == 201
    assert boq.json()['quantity'] == 35
    assert boq.json()['amount'] == 84000
    repeated_model = client.put(f"/api/projects/{project['id']}/model", json={
        'levels': [{'id': 'level-1', 'name': 'Ground Floor', 'rooms': [
            {'id': 'room-1', 'name': 'Studio', 'length_m': 5, 'width_m': 7}
        ]}]
    })
    assert repeated_model.json()['version'] == 3
    assert client.get(f"/api/projects/{project['id']}/boq").json()[0]['quantity'] == 35
    assert client.patch(f"/api/projects/{project['id']}/boq/{boq.json()['id']}", json={'unit_rate': 2500}).json()['amount'] == 87500
    assert client.get(f"/api/projects/{project['id']}/boq").json()[0]['unit_rate'] == 2500
    assert client.delete(f"/api/projects/{project['id']}/boq/{boq.json()['id']}").status_code == 204
    assert client.delete(f"/api/projects/{project['id']}").status_code == 204
    assert client.get(f"/api/projects/{project['id']}").status_code == 404


def test_room_walls_and_roof_are_saved_and_validated(client):
    model = client.get('/api/projects/demo-project/model').json()
    room = model['levels'][0]['rooms'][0]
    room['walls'] = [
        {'id': f"living-room-{side}", 'side': side, 'height_m': 3, 'thickness_m': 0.15, 'material': 'Masonry', 'openings': []}
        for side in ['north', 'east', 'south', 'west']
    ]
    room['walls'][0]['openings'] = [{'id': 'north-window', 'type': 'window', 'offset_m': 1.5, 'width_m': 1.2, 'height_m': 1.2, 'sill_height_m': 0.9}]
    room['walls'][1]['openings'] = [{'id': 'east-door', 'type': 'door', 'offset_m': 1, 'width_m': 0.9, 'height_m': 2, 'sill_height_m': 0}]
    room['roof'] = {'type': 'gable', 'thickness_m': 0.15, 'overhang_m': 0.4, 'pitch_deg': 30, 'material': 'Tile'}
    saved = client.put('/api/projects/demo-project/model', json=model)
    assert saved.status_code == 200
    stored_room = client.get('/api/projects/demo-project/model').json()['levels'][0]['rooms'][0]
    assert len(stored_room['walls']) == 4
    assert stored_room['walls'][0]['height_m'] == 3
    assert stored_room['walls'][0]['openings'][0]['type'] == 'window'
    assert stored_room['walls'][1]['openings'][0]['type'] == 'door'
    assert stored_room['roof']['type'] == 'gable'
    assert stored_room['roof']['pitch_deg'] == 30

    room['walls'][0]['side'] = 'diagonal'
    assert client.put('/api/projects/demo-project/model', json=model).status_code == 422
    room['walls'][0]['side'] = 'north'
    room['walls'][0]['openings'][0]['offset_m'] = 4.5
    assert client.put('/api/projects/demo-project/model', json=model).status_code == 422


def test_local_building_brief_generates_floors_rooms_and_furnishings(client):
    response = client.post('/api/projects/demo-project/building-brief', json={
        'brief': 'A 2-floor house, 10 m wide by 15 m long, with 3 bedrooms and 2 bathrooms.'
    })
    assert response.status_code == 200, response.text
    payload = response.json()
    assert '2 floors' in payload['summary']
    model = payload['model']
    assert model['metadata']['footprint_width_m'] == 10
    assert model['metadata']['footprint_length_m'] == 15
    assert model['metadata']['floor_count'] == 2
    assert len(model['levels']) == 2
    ground, upper = model['levels']
    assert ground['id'] == 'ground-floor'
    assert ground['rooms'][0]['id'] == 'living-room'  # keeps existing BOQ references valid
    assert all(len(room['walls']) == 4 for level in model['levels'] for room in level['rooms'])
    assert all(room['furniture'] for level in model['levels'] for room in level['rooms'])
    assert any(item['type'] == 'door' for room in ground['rooms'] for wall in room['walls'] for item in wall['openings'])
    assert any(item['type'] == 'window' for room in ground['rooms'] for wall in room['walls'] for item in wall['openings'])
    assert all(room['roof'] is None for room in ground['rooms'])
    assert all(room['roof']['type'] == 'flat' for room in upper['rooms'])
    assert round(sum(room['area_m2'] for room in ground['rooms']), 1) == 120.8
    all_rooms = [room for level in model['levels'] for room in level['rooms']]
    assert sum(room['name'].startswith('Bedroom') for room in all_rooms) == 3
    assert sum(room['name'].startswith('Bathroom') for room in all_rooms) == 2
    assert client.get('/api/projects/demo-project/boq').json()[0]['amount'] == 28125
    assert client.post('/api/projects/demo-project/building-brief', json={'brief': 'A two-floor house with three bedrooms'}).status_code == 422


def test_three_floor_six_bedroom_brief_has_complete_walls_and_roof(client):
    response = client.post('/api/projects/demo-project/building-brief', json={
        'brief': 'A three-floor home, 10 m wide by 50 m long, with 6 bedrooms and 3 bathrooms.'
    })
    assert response.status_code == 200, response.text
    levels = response.json()['model']['levels']
    assert len(levels) == 3
    rooms = [room for level in levels for room in level['rooms']]
    assert sum(room['name'].startswith('Bedroom') for room in rooms) == 6
    assert all({wall['side'] for wall in room['walls']} == {'north', 'east', 'south', 'west'} for room in rooms)
    assert all(room['furniture'] for room in rooms)
    assert all(room['roof'] is None for level in levels[:-1] for room in level['rooms'])
    assert all(room['roof'] is not None for room in levels[-1]['rooms'])
    assert all(opening['offset_m'] + opening['width_m'] <= (room['length_m'] if wall['side'] in {'north', 'south'} else room['width_m']) + 1e-6
               for room in rooms for wall in room['walls'] for opening in wall['openings'])
    assert all(any(room['name'] == 'Stair Hall' for room in level['rooms']) for level in levels[:-1])
    assert any(room['name'] == 'Stair Landing' for room in levels[-1]['rooms'])
    assert all(any(room['name'] == 'Hallway' for room in level['rooms']) for level in levels)
    stair_rooms = [next(room for room in level['rooms'] if room['name'] in {'Stair Hall', 'Stair Landing'}) for level in levels]
    assert len({(response.json()['model']['metadata']['room_placements'][room['id']]['x_m'], response.json()['model']['metadata']['room_placements'][room['id']]['z_m']) for room in stair_rooms}) == 1
    assert sum(item['kind'] == 'stairs' for room in rooms for item in room['furniture']) == 2
    assert not any(item['kind'] == 'stairs' for room in levels[-1]['rooms'] for item in room['furniture'])
    bathrooms = [room for room in rooms if room['name'].startswith('Bathroom')]
    assert len(bathrooms) == 3
    assert all({'Toilet', 'Wash basin', 'Shower enclosure'} <= {item['name'] for item in room['furniture']} for room in bathrooms)
    assert all(room['length_m'] <= 2.6 and room['width_m'] <= 2.6 for room in bathrooms)


def test_pool_is_added_to_site_features_when_requested(client):
    response = client.post('/api/projects/demo-project/building-brief', json={
        'brief': 'A two-floor home, 10 m wide by 20 m long, with 3 bedrooms, 2 bathrooms and a 9 m by 4 m swimming pool.'
    })
    assert response.status_code == 200, response.text
    model = response.json()['model']
    assert model['metadata']['site_features']['pool'] == {'length_m': 9, 'width_m': 4, 'depth_m': 1.5}


def test_square_and_circular_shape_briefs_and_lawn_option(client):
    square = client.post('/api/projects/demo-project/building-brief', json={
        'brief': 'A one-floor home, 10 m wide by 20 m long, with a square footprint and lawn area.'
    })
    assert square.status_code == 200
    square_meta = square.json()['model']['metadata']
    assert square_meta['building_shape'] == 'square'
    assert square_meta['footprint_width_m'] == square_meta['footprint_length_m'] == 20
    assert square_meta['site_features']['lawn'] is True

    circle = client.post('/api/projects/demo-project/building-brief', json={
        'brief': 'A one-floor home, 10 m wide by 10 m long, with a circular footprint.'
    })
    assert circle.status_code == 200
    assert circle.json()['model']['metadata']['building_shape'] == 'circular'


def test_room_furniture_must_fit_in_room(client):
    model = client.get('/api/projects/demo-project/model').json()
    room = model['levels'][0]['rooms'][0]
    room['furniture'] = [{
        'id': 'oversized-sofa', 'name': 'Sofa', 'kind': 'sofa', 'x_m': 4, 'z_m': 0,
        'width_m': 2, 'depth_m': 1, 'height_m': 0.8, 'color': '#718878',
    }]
    assert client.put('/api/projects/demo-project/model', json=model).status_code == 422


def test_reviewed_boq_rows_import_atomically(client):
    result = client.post('/api/projects/demo-project/boq/import', json={'items': [
        {'room_id': 'living-room', 'description': 'Wall tile', 'unit': 'm2', 'unit_rate': 900},
        {'room_id': 'living-room', 'description': 'Skirting', 'unit': 'm2', 'unit_rate': 250},
    ]})
    assert result.status_code == 201
    assert [item['amount'] for item in result.json()] == [18000, 5000]
    assert len(client.get('/api/projects/demo-project/boq').json()) == 3

    failed = client.post('/api/projects/demo-project/boq/import', json={'items': [
        {'room_id': 'living-room', 'description': 'Valid row', 'unit_rate': 10},
        {'room_id': 'other-project-room', 'description': 'Invalid row', 'unit_rate': 20},
    ]})
    assert failed.status_code == 422
    assert len(client.get('/api/projects/demo-project/boq').json()) == 3


def test_validation_and_missing_project(client):
    assert client.post('/api/projects/demo-project/changes/preview', json={'room_id': 'missing', 'width_m': 7}).status_code == 404
    assert client.post('/api/projects/demo-project/changes/preview', json={'room_id': 'living-room', 'width_m': 4}).status_code == 422
    assert client.post('/api/projects/demo-project/boq', json={'room_id': 'missing', 'description': 'Bad', 'unit_rate': 1}).status_code == 422
    assert client.post('/api/projects/demo-project/boq', json={'room_id': 'living-room', 'description': 'Bad unit', 'unit': 'ea', 'unit_rate': 1}).status_code == 422
    assert client.post('/api/projects', json={'name': 'Bad', 'units': 'imperial'}).status_code == 422
    assert client.post('/api/projects', json={'name': 'Bad', 'model': {'levels': [{'id': 'L1', 'name': 'Level 1', 'rooms': [{'id': 'R1', 'name': 'Invalid', 'length_m': -1, 'width_m': 2}]}]}}).status_code == 422
    assert client.get('/api/projects/missing').status_code == 404


def test_schedule_and_procurement_inputs_can_be_updated_and_removed(client):
    preview = client.post('/api/projects/demo-project/changes/preview', json={'room_id': 'living-room', 'width_m': 6}).json()
    task = client.post('/api/projects/demo-project/schedule/tasks', json={
        'room_id': 'living-room', 'name': 'Floor installation', 'duration_days': 5,
        'width_change_days_per_m': 1.5, 'status': 'planned',
    })
    assert task.status_code == 201
    assert client.post(f"/api/projects/demo-project/changes/{preview['id']}/apply", json={'confirmed': True}).status_code == 409
    task_id = task.json()['id']
    updated_task = client.patch(f'/api/projects/demo-project/schedule/tasks/{task_id}', json={'duration_days': 6, 'status': 'in_progress', 'width_change_days_per_m': None})
    assert updated_task.status_code == 200
    assert updated_task.json()['duration_days'] == 6
    assert updated_task.json()['width_change_days_per_m'] is None
    assert client.delete(f'/api/projects/demo-project/schedule/tasks/{task_id}').status_code == 204
    assert client.get('/api/projects/demo-project/schedule/tasks').json() == []

    item = client.post('/api/projects/demo-project/procurement', json={
        'room_id': 'living-room', 'description': 'Floor tile', 'quantity_per_m2': 1.1,
        'unit_rate': 1200, 'lead_time_days': 14,
    })
    assert item.status_code == 201
    item_id = item.json()['id']
    updated_item = client.patch(f'/api/projects/demo-project/procurement/{item_id}', json={'unit_rate': None, 'lead_time_days': None})
    assert updated_item.status_code == 200
    assert updated_item.json()['unit_rate'] is None
    assert updated_item.json()['lead_time_days'] is None
    assert client.delete(f'/api/projects/demo-project/procurement/{item_id}').status_code == 204
    assert client.get('/api/projects/demo-project/procurement').json() == []


def test_schedule_and_procurement_imports_are_atomic(client):
    schedule = client.post('/api/projects/demo-project/schedule/tasks/import', json={'items': [
        {'room_id': 'living-room', 'name': 'Tile procurement', 'duration_days': 3},
        {'room_id': 'living-room', 'name': 'Tile installation', 'duration_days': 5, 'width_change_days_per_m': 1.2},
    ]})
    assert schedule.status_code == 201
    assert len(client.get('/api/projects/demo-project/schedule/tasks').json()) == 2
    invalid_schedule = client.post('/api/projects/demo-project/schedule/tasks/import', json={'items': [
        {'room_id': 'living-room', 'name': 'Valid task', 'duration_days': 1},
        {'room_id': 'missing-room', 'name': 'Invalid task', 'duration_days': 2},
    ]})
    assert invalid_schedule.status_code == 422
    assert len(client.get('/api/projects/demo-project/schedule/tasks').json()) == 2

    procurement = client.post('/api/projects/demo-project/procurement/import', json={'items': [
        {'room_id': 'living-room', 'description': 'Tile', 'quantity_per_m2': 1.1, 'unit_rate': 900},
        {'room_id': 'living-room', 'description': 'Adhesive', 'quantity_per_m2': 0.2, 'unit_rate': 250},
    ]})
    assert procurement.status_code == 201
    assert len(client.get('/api/projects/demo-project/procurement').json()) == 2
    invalid_procurement = client.post('/api/projects/demo-project/procurement/import', json={'items': [
        {'room_id': 'living-room', 'description': 'Valid', 'quantity_per_m2': 1},
        {'room_id': 'missing-room', 'description': 'Invalid', 'quantity_per_m2': 1},
    ]})
    assert invalid_procurement.status_code == 422
    assert len(client.get('/api/projects/demo-project/procurement').json()) == 2


def test_natural_language_parser_offline_fallback(client, monkeypatch):
    monkeypatch.setenv("CONSTRUCTMIND_LLM_PROVIDER", "disabled")
    result = client.post('/api/projects/demo-project/requests/parse', json={
        'text': 'Make the Living Room 2 metres wider'
    }).json()
    assert result['source'] == 'deterministic'
    assert result['room_id'] == 'living-room'
    assert result['width_m'] == 6
    assert result['preview']['area_delta_m2'] == 10
    assert result['preview']['cost_delta'] == 15000
    unclear = client.post('/api/projects/demo-project/requests/parse', json={'text': 'Change the Living Room'}).json()
    assert unclear['width_m'] is None
    assert unclear['ambiguities']
    assert client.get('/api/capabilities').json()['llm']['available'] is False


def test_local_document_upload_extraction_and_review(client):
    csv_content = b"item,quantity,rate\nTile,10,1250\n"
    response = client.post('/api/projects/demo-project/documents', files={
        'file': ('boq.csv', csv_content, 'text/csv')
    })
    assert response.status_code == 201
    document = response.json()
    assert document['status'] == 'needs_review'
    assert document['extraction']['rows'][0] == {'item': 'Tile', 'quantity': '10', 'rate': '1250'}
    storage = __import__('pathlib').Path(__file__).resolve().parents[1] / 'uploads' / 'demo-project' / f"{document['id']}.csv"
    assert storage.exists()
    reviewed = client.put(f"/api/projects/demo-project/documents/{document['id']}/review", json={
        'reviewed_data': {'rows': [{'item': 'Tile', 'quantity': 10, 'rate': 1250}]}
    })
    assert reviewed.json()['status'] == 'reviewed'
    assert reviewed.json()['reviewed_data']['rows'][0]['quantity'] == 10
    assert client.delete(f"/api/projects/demo-project/documents/{document['id']}").status_code == 204
    assert not storage.exists()

    workbook = Workbook()
    sheet = workbook.active
    sheet.append(['item', 'area'])
    sheet.append(['Living Room', 20])
    buffer = io.BytesIO()
    workbook.save(buffer)
    xlsx = client.post('/api/projects/demo-project/documents', files={
        'file': ('takeoff.xlsx', buffer.getvalue(), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    })
    assert xlsx.status_code == 201
    assert xlsx.json()['extraction']['rows'][0] == {'item': 'Living Room', 'area': 20}
    assert client.delete(f"/api/projects/demo-project/documents/{xlsx.json()['id']}").status_code == 204

    pdf = pymupdf.open()
    page = pdf.new_page()
    page.insert_text((72, 72), 'Sample drawing notes')
    pdf_buffer = io.BytesIO(pdf.tobytes())
    pdf.close()
    pdf_result = client.post('/api/projects/demo-project/documents', files={
        'file': ('notes.pdf', pdf_buffer.getvalue(), 'application/pdf')
    })
    assert pdf_result.status_code == 201
    assert 'Sample drawing notes' in pdf_result.json()['extraction']['text']
    assert any('unreviewed extracted content' in value for value in client.get('/api/projects/demo-project/verification').json()['unknowns'])
    assert client.delete(f"/api/projects/demo-project/documents/{pdf_result.json()['id']}").status_code == 204


def test_document_upload_rejects_unsupported_type(client):
    response = client.post('/api/projects/demo-project/documents', files={'file': ('model.ifc', b'IFC', 'application/octet-stream')})
    assert response.status_code == 415


def test_project_scoped_conversation_uses_proposal_flow(client, monkeypatch):
    monkeypatch.setenv('CONSTRUCTMIND_LLM_PROVIDER', 'disabled')
    result = client.post('/api/projects/demo-project/conversation', json={
        'text': 'Make the Living Room 2 metres wider'
    })
    assert result.status_code == 201
    turn = result.json()
    assert turn['interpretation']['width_m'] == 6
    assert 'proposal only' in turn['assistant_text']
    assert client.get('/api/project').json()['room']['width_m'] == 4
    history = client.get('/api/projects/demo-project/conversation').json()
    assert history[0]['id'] == turn['id']


def test_explicit_schedule_and_procurement_impact_rules(client):
    task = client.post('/api/projects/demo-project/schedule/tasks', json={
        'room_id': 'living-room', 'name': 'Floor finish installation', 'duration_days': 10,
        'width_change_days_per_m': 0.5, 'status': 'planned'
    })
    assert task.status_code == 201
    procurement = client.post('/api/projects/demo-project/procurement', json={
        'room_id': 'living-room', 'description': 'Flooring material', 'unit': 'm2',
        'quantity_per_m2': 1, 'unit_rate': 3000, 'lead_time_days': 21
    })
    assert procurement.status_code == 201
    preview = client.post('/api/projects/demo-project/changes/preview', json={
        'room_id': 'living-room', 'width_m': 7
    }).json()
    assert preview['after']['schedule_impacts'][0]['duration_delta_days'] == 1.5
    procurement_impact = preview['after']['procurement_impacts'][0]
    assert procurement_impact['quantity_delta'] == 15
    assert procurement_impact['cost_delta'] == 45000
    assert procurement_impact['lead_time_days'] == 21
    assert client.post(f"/api/projects/demo-project/changes/{preview['id']}/reject").json()['status'] == 'rejected'


def test_missing_schedule_rules_remain_unknown(client):
    client.post('/api/projects/demo-project/schedule/tasks', json={
        'room_id': 'living-room', 'name': 'Wall finish', 'duration_days': 4
    })
    preview = client.post('/api/projects/demo-project/changes/preview', json={
        'room_id': 'living-room', 'width_m': 7
    }).json()
    assert preview['after']['schedule_impacts'][0]['impact'] == 'unknown'
    assert preview['after']['schedule_impacts'][0]['duration_delta_days'] is None


def test_preview_invalidated_by_rate_change(client):
    preview = client.post('/api/projects/demo-project/changes/preview', json={
        'room_id': 'living-room', 'width_m': 7
    }).json()
    updated = client.patch('/api/projects/demo-project/boq/demo-flooring', json={'unit_rate': 1600})
    assert updated.status_code == 200
    response = client.post(f"/api/projects/demo-project/changes/{preview['id']}/apply", json={'confirmed': True})
    assert response.status_code == 409
    assert client.get('/api/project').json()['room']['area_m2'] == 20


def test_verification_reports_unknown_schedule_without_claiming_impact(client):
    verification = client.get('/api/projects/demo-project/verification').json()
    assert verification['status'] == 'pass'
    assert any('schedule' in item.lower() for item in verification['unknowns'])
    report = client.post('/api/projects/demo-project/reports', json={}).json()
    assert report['budget_check'] is None
    assert report['configured_boq_total'] == 30000
    assert any(item['type'] == 'boq_item' and item['id'] == 'demo-flooring' for item in report['evidence'])


def test_missing_rate_ambiguous_rooms_and_dimension_boundaries(client):
    model = {'levels': [{'id': 'level-a', 'name': 'Ground Floor', 'rooms': [
        {'id': 'room-a', 'name': 'Living Room', 'length_m': 5, 'width_m': 4},
        {'id': 'room-b', 'name': 'Dining Room', 'length_m': 3, 'width_m': 3},
    ]}]}
    created = client.post('/api/projects', json={'id': 'no-rates', 'name': 'No Rates', 'model': model})
    assert created.status_code == 201
    ambiguous = client.post('/api/projects/no-rates/requests/parse', json={'text': 'Set width to 7 m'}).json()
    assert ambiguous['width_m'] is None
    assert 'which room' in ambiguous['ambiguities'][0].lower()
    single = client.post('/api/projects', json={'id': 'unknown-cost', 'name': 'Unknown Cost', 'model': {
        'levels': [{'id': 'one-level', 'name': 'Ground Floor', 'rooms': [
            {'id': 'one-room', 'name': 'Living Room', 'length_m': 5, 'width_m': 4}
        ]}]
    }})
    assert single.status_code == 201
    parsed = client.post('/api/projects/unknown-cost/requests/parse', json={
        'text': 'Set Living Room width to 7 m'
    }).json()
    assert parsed['width_m'] == 7
    assert parsed['preview']['area_delta_m2'] == 15
    assert parsed['preview']['cost_delta'] is None
    preview = client.post('/api/projects/unknown-cost/changes/preview', json={
        'room_id': 'one-room', 'width_m': 7
    }).json()
    assert preview['cost_delta'] is None
    assert client.post('/api/projects/unknown-cost/changes/preview', json={
        'room_id': 'one-room', 'width_m': 10001
    }).status_code == 422
    too_large = client.post('/api/projects/unknown-cost/requests/parse', json={
        'text': 'Set Living Room width to 10001 m'
    }).json()
    assert too_large['width_m'] is None
    assert client.post('/api/projects/unknown-cost/changes/preview', json={
        'room_id': 'one-room', 'width_m': 0
    }).status_code == 422
