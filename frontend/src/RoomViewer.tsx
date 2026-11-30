import { Canvas, useThree } from '@react-three/fiber';
import { Grid, OrbitControls } from '@react-three/drei';
import { BoxGeometry, BufferGeometry, CanvasTexture, Float32BufferAttribute, DoubleSide } from 'three';
import { useLayoutEffect, useMemo } from 'react';

type Opening = { id: string; type: 'door' | 'window'; offset_m: number; width_m: number; height_m: number; sill_height_m: number };
type Wall = { id: string; side: 'north' | 'east' | 'south' | 'west'; height_m: number; thickness_m: number; material: string; openings?: Opening[] };
type Roof = { type: 'flat' | 'gable'; thickness_m: number; overhang_m: number; pitch_deg: number; material: string };
type Furniture = { id: string; name: string; kind: string; x_m: number; z_m: number; width_m: number; depth_m: number; height_m: number; color: string };
type Room = { id: string; name: string; length_m: number; width_m: number; area_m2: number; elevation_m?: number; level_order?: number; walls?: Wall[]; roof?: Roof | null; furniture?: Furniture[] };
type DesignPalette = 'natural' | 'sand' | 'ocean' | 'slate' | 'terracotta' | 'forest' | 'ivory' | 'midnight';
const PALETTES: Record<DesignPalette, { wall: string; floor: string; roof: string; trim: string; highlight: string; accent: string; tile: string; door: string; lawn: string }> = {
  natural: { wall: '#c9c5b8', floor: '#d5c6a8', roof: '#a8654d', trim: '#765943', highlight: '#91ad87', accent: '#b37c56', tile: '#d4d2c7', door: '#765943', lawn: '#78946c' },
  sand: { wall: '#ddc9a9', floor: '#d7c49f', roof: '#9b704d', trim: '#72553d', highlight: '#d8ad65', accent: '#ba8658', tile: '#e6dcc8', door: '#76553d', lawn: '#91a674' },
  ocean: { wall: '#b7cbd0', floor: '#c7dcda', roof: '#4e7284', trim: '#415966', highlight: '#70aeb0', accent: '#547f88', tile: '#b9d4d7', door: '#415966', lawn: '#719987' },
  slate: { wall: '#828c91', floor: '#a1a8a5', roof: '#3e4c54', trim: '#344148', highlight: '#9aaf95', accent: '#65757a', tile: '#a9b1b2', door: '#344148', lawn: '#687d69' },
  terracotta: { wall: '#d6b5a2', floor: '#bc8e70', roof: '#9d5141', trim: '#633f35', highlight: '#d5a274', accent: '#a85842', tile: '#d6b09a', door: '#633f35', lawn: '#7f8b5d' },
  forest: { wall: '#c0c8b7', floor: '#aeb69b', roof: '#43574b', trim: '#34463b', highlight: '#a4b58c', accent: '#61775a', tile: '#c7cbb9', door: '#34463b', lawn: '#637c5b' },
  ivory: { wall: '#eee9dc', floor: '#d7c8ad', roof: '#6e7470', trim: '#555c58', highlight: '#b8c59a', accent: '#c4a77f', tile: '#dfe3dd', door: '#715e4b', lawn: '#829873' },
  midnight: { wall: '#58636a', floor: '#8f9693', roof: '#29333b', trim: '#252e35', highlight: '#9eaf9f', accent: '#926f55', tile: '#9aa8a8', door: '#382f2a', lawn: '#516a58' },
};

function CameraSetup({ position, target }: { position: [number, number, number]; target: [number, number, number] }) {
  const camera = useThree(state => state.camera);
  const controls = useThree(state => state.controls) as { target: { set: (x: number, y: number, z: number) => void }; update: () => void } | null;
  useLayoutEffect(() => {
    controls?.target.set(...target);
    camera.position.set(...position);
    controls?.update();
    if (!controls) camera.lookAt(...target);
    camera.updateProjectionMatrix();
  }, [camera, controls, position[0], position[1], position[2], target[0], target[1], target[2]]);
  return null;
}

function roomFloorColor(name: string, colors: typeof PALETTES.natural) {
  const room = name.toLowerCase();
  if (/(bath|ensuite|wc|toilet|washroom)/.test(room)) return colors.tile;
  if (/(kitchen|utility|laundry|garage)/.test(room)) return colors.floor;
  return colors.floor;
}

function makeFloorTexture(name: string, length: number, width: number, colors: typeof PALETTES.natural) {
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(128, Math.min(1024, Math.ceil(length * 64)));
  canvas.height = Math.max(128, Math.min(1024, Math.ceil(width * 64)));
  const ctx = canvas.getContext('2d');
  if (ctx) {
    ctx.fillStyle = roomFloorColor(name, colors); ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.strokeStyle = 'rgba(67,57,43,.13)'; ctx.lineWidth = 2;
    const tileRooms = /(bath|ensuite|wc|toilet|washroom|kitchen|utility|garage)/i.test(name);
    const stepX = canvas.width * (tileRooms ? .18 : .3);
    const stepY = canvas.height * (tileRooms ? .18 : .22);
    for (let x = stepX; x < canvas.width; x += stepX) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, canvas.height); ctx.stroke(); }
    for (let y = stepY; y < canvas.height; y += stepY) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(canvas.width, y); ctx.stroke(); }
  }
  const texture = new CanvasTexture(canvas);
  texture.needsUpdate = true;
  return texture;
}

function RoomMesh({ room, positionX, positionZ, selected, onSelect, viewMode, colors, buildingShape, showRoomRoof, circularCenter, circularRadius }: { room: Room; positionX: number; positionZ: number; selected: boolean; onSelect: () => void; viewMode: 'exterior' | 'interior'; colors: typeof PALETTES.natural; buildingShape: string; showRoomRoof: boolean; circularCenter: [number, number]; circularRadius: number }) {
  const walls = room.walls ?? [];
  const wallHeight = Math.max(2.4, ...walls.map(wall => wall.height_m));
  const roof = room.roof;
  const floorTexture = useMemo(() => makeFloorTexture(room.name, room.length_m, room.width_m, colors), [room.name, room.length_m, room.width_m, colors.floor, colors.tile]);
  const gableGeometry = useMemo(() => {
    if (!roof || roof.type !== 'gable') return null;
    const halfLength = room.length_m / 2 + roof.overhang_m;
    const halfWidth = room.width_m / 2 + roof.overhang_m;
    const eaveY = 0.16 + wallHeight;
    const ridgeY = eaveY + halfWidth * Math.tan(roof.pitch_deg * Math.PI / 180);
    const points = [
      -halfLength,eaveY,-halfWidth, halfLength,eaveY,-halfWidth, halfLength,ridgeY,0,
      -halfLength,eaveY,-halfWidth, halfLength,ridgeY,0, -halfLength,ridgeY,0,
      -halfLength,eaveY,halfWidth, halfLength,ridgeY,0, halfLength,eaveY,halfWidth,
      -halfLength,eaveY,halfWidth, -halfLength,ridgeY,0, halfLength,ridgeY,0,
    ];
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new Float32BufferAttribute(points, 3));
    geometry.computeVertexNormals();
    return geometry;
  }, [room.length_m, room.width_m, roof?.type, roof?.overhang_m, roof?.pitch_deg, wallHeight]);
  return <group position={[positionX + room.length_m / 2, room.elevation_m ?? 0, positionZ + room.width_m / 2]} onClick={event => { event.stopPropagation(); onSelect(); }}>
    {!(buildingShape === 'circular' && viewMode === 'exterior') && !(buildingShape === 'circular' && viewMode === 'interior') && <><mesh receiveShadow><boxGeometry args={[room.length_m, 0.16, room.width_m]} /><meshStandardMaterial color={selected ? colors.highlight : roomFloorColor(room.name, colors)} roughness={0.8} transparent={viewMode === 'interior'} opacity={viewMode === 'interior' ? 0.72 : 1} depthWrite={viewMode !== 'interior'} /></mesh>
    {viewMode === 'interior' && <mesh position={[0, 0.082, 0]} rotation={[-Math.PI / 2, 0, 0]} receiveShadow><planeGeometry args={[room.length_m, room.width_m]}/><meshStandardMaterial map={floorTexture} roughness={0.92} transparent opacity={selected ? 0.92 : 0.82} /></mesh>}
    <lineSegments position={[0, 0.085, 0]}><edgesGeometry args={[new BoxGeometry(room.length_m, 0.17, room.width_m)]} /><lineBasicMaterial color={selected ? '#174c2e' : '#657161'} linewidth={selected ? 2 : 1} /></lineSegments></>}
    {!(buildingShape === 'circular' && viewMode === 'exterior') && walls.map(wall => <WallMeshes key={wall.id} room={room} wall={wall} viewMode={viewMode} colors={colors} circularBoundary={buildingShape === 'circular' && viewMode === 'interior' ? { center: circularCenter, radius: circularRadius, roomX: positionX, roomZ: positionZ } : undefined} />)}
    {buildingShape !== 'circular' && viewMode === 'exterior' && showRoomRoof && roof?.type === 'flat' && <mesh position={[0, 0.16 + wallHeight + roof.thickness_m / 2, 0]} castShadow receiveShadow><boxGeometry args={[room.length_m + 2 * roof.overhang_m, roof.thickness_m, room.width_m + 2 * roof.overhang_m]}/><meshStandardMaterial color={colors.roof} roughness={0.9} /></mesh>}
    {buildingShape !== 'circular' && viewMode === 'exterior' && showRoomRoof && roof?.type === 'gable' && gableGeometry && <mesh geometry={gableGeometry} castShadow receiveShadow><meshStandardMaterial color={colors.roof} side={DoubleSide} roughness={0.9}/></mesh>}
    {viewMode === 'interior' && (room.furniture ?? []).map(item => <FurnitureMesh key={item.id} item={item} room={room} />)}
    {viewMode === 'interior' && <RoomLabel name={room.name} selected={selected} length={room.length_m} width={room.width_m} />}
  </group>;
}

function BuildingRoof({ length, width, baseY, roof, colors }: { length: number; width: number; baseY: number; roof: Roof; colors: typeof PALETTES.natural }) {
  const overhang = roof.overhang_m;
  const thickness = roof.thickness_m;
  const gable = useMemo(() => {
    if (roof.type !== 'gable') return null;
    const halfLength = length / 2 + overhang;
    const halfWidth = width / 2 + overhang;
    const rise = halfWidth * Math.tan(roof.pitch_deg * Math.PI / 180);
    const vertices = [
      -halfLength, 0, -halfWidth, halfLength, 0, -halfWidth, halfLength, rise, 0,
      -halfLength, 0, -halfWidth, halfLength, rise, 0, -halfLength, rise, 0,
      -halfLength, 0, halfWidth, halfLength, rise, 0, halfLength, 0, halfWidth,
      -halfLength, 0, halfWidth, -halfLength, rise, 0, halfLength, rise, 0,
    ];
    const geometry = new BufferGeometry();
    geometry.setAttribute('position', new Float32BufferAttribute(vertices, 3));
    geometry.computeVertexNormals();
    return geometry;
  }, [length, width, overhang, roof.type, roof.pitch_deg]);
  if (roof.type === 'flat') return <group position={[length / 2, baseY, width / 2]}>
    <mesh position={[0, thickness / 2, 0]} castShadow receiveShadow><boxGeometry args={[length + overhang * 2, thickness, width + overhang * 2]} /><meshStandardMaterial color={colors.roof} roughness={0.86} /></mesh>
    <mesh position={[0, thickness * 0.45, 0]}><boxGeometry args={[length + overhang * 2 + 0.12, 0.09, width + overhang * 2 + 0.12]} /><meshStandardMaterial color={colors.trim} roughness={0.75} /></mesh>
  </group>;
  return gable ? <group position={[length / 2, baseY, width / 2]}><mesh geometry={gable} castShadow receiveShadow><meshStandardMaterial color={colors.roof} side={DoubleSide} roughness={0.82}/></mesh><mesh position={[0, 0.08, 0]}><boxGeometry args={[length + overhang * 2 + 0.12, 0.16, 0.16]}/><meshStandardMaterial color={colors.trim}/></mesh></group> : null;
}

function RoomLabel({ name, selected, length, width }: { name: string; selected: boolean; length: number; width: number }) {
  const texture = useMemo(() => {
    const canvas = document.createElement('canvas');
    canvas.width = 512; canvas.height = 112;
    const context = canvas.getContext('2d');
    if (context) {
      context.fillStyle = selected ? '#284d35' : '#fffdf6';
      context.beginPath(); context.roundRect(8, 8, 496, 96, 22); context.fill();
      context.fillStyle = selected ? '#ffffff' : '#344238';
      context.font = 'bold 42px system-ui, sans-serif'; context.textAlign = 'center'; context.textBaseline = 'middle';
      context.fillText(name, 256, 56, 460);
    }
    return new CanvasTexture(canvas);
  }, [name, selected]);
  return <mesh position={[0, 0.22, 0]} rotation={[-Math.PI / 2, 0, 0]}><planeGeometry args={[Math.min(5.5, Math.max(2.2, length * 0.45)), Math.min(1.2, Math.max(0.65, width * 0.25))]}/><meshBasicMaterial map={texture} transparent toneMapped={false} depthWrite={false}/></mesh>;
}

function FurnitureMesh({ item, room }: { item: Furniture; room: Room }) {
  const x = item.x_m + item.width_m / 2 - room.length_m / 2;
  const z = item.z_m + item.depth_m / 2 - room.width_m / 2;
  const y = 0.16;
  const makeMaterial = () => <meshStandardMaterial color={item.color} roughness={0.78} />;
  if (item.kind === 'bed') return <group position={[x, y, z]}><mesh position={[0, item.height_m * 0.25, 0]} castShadow><boxGeometry args={[item.width_m, item.height_m * 0.5, item.depth_m]} />{makeMaterial()}</mesh><mesh position={[0, item.height_m * 0.66, 0]} castShadow><boxGeometry args={[item.width_m * 0.94, item.height_m * 0.32, item.depth_m * 0.92]} /><meshStandardMaterial color="#f1eadc" roughness={0.95} /></mesh><mesh position={[0, item.height_m * 0.55, -item.depth_m * 0.38]} castShadow><boxGeometry args={[item.width_m * 0.9, item.height_m * 0.18, item.depth_m * 0.12]} />{makeMaterial()}</mesh></group>;
  if (item.kind === 'sofa') return <group position={[x, y, z]}><mesh position={[0, item.height_m * 0.34, 0]} castShadow><boxGeometry args={[item.width_m, item.height_m * 0.45, item.depth_m]} />{makeMaterial()}</mesh><mesh position={[0, item.height_m * 0.7, -item.depth_m * 0.36]} castShadow><boxGeometry args={[item.width_m, item.height_m * 0.55, item.depth_m * 0.24]} />{makeMaterial()}</mesh></group>;
  if (item.kind === 'table' || item.kind === 'dining_table' || item.kind === 'desk' || item.kind === 'island' || item.kind === 'counter' || item.kind === 'vanity' || item.kind === 'coffee_table' || item.kind === 'console') {
    const top = item.kind === 'coffee_table' ? Math.min(item.height_m, 0.45) : item.kind === 'dining_table' || item.kind === 'desk' || item.kind === 'island' ? Math.min(item.height_m, 0.82) : item.height_m;
    const leg = Math.min(0.08, item.width_m * 0.08, item.depth_m * 0.08);
    return <group position={[x, y, z]}><mesh position={[0, top - 0.06, 0]} castShadow><boxGeometry args={[item.width_m, 0.12, item.depth_m]} />{makeMaterial()}</mesh>{[[ -1, -1 ], [1, -1], [-1, 1], [1, 1]].map(([sx, sz], index) => <mesh key={index} position={[sx * (item.width_m / 2 - leg), (top - 0.12) / 2, sz * (item.depth_m / 2 - leg)]} castShadow><boxGeometry args={[leg, top - 0.12, leg]} />{makeMaterial()}</mesh>)}</group>;
  }
  if (item.kind === 'chair') return <group position={[x, y, z]}><mesh position={[0, item.height_m * 0.35, 0]} castShadow><boxGeometry args={[item.width_m, item.height_m * 0.22, item.depth_m]} />{makeMaterial()}</mesh><mesh position={[0, item.height_m * 0.68, -item.depth_m * 0.38]} castShadow><boxGeometry args={[item.width_m, item.height_m * 0.52, item.depth_m * 0.2]} />{makeMaterial()}</mesh></group>;
  if (item.kind === 'nightstand') return <mesh position={[x, y + item.height_m / 2, z]} castShadow><boxGeometry args={[item.width_m, item.height_m, item.depth_m]} />{makeMaterial()}</mesh>;
  if (item.kind === 'toilet') return <group position={[x, y, z]}><mesh position={[0, 0.2, item.depth_m * 0.12]} castShadow><cylinderGeometry args={[item.width_m * 0.46, item.width_m * 0.5, 0.4, 16]} />{makeMaterial()}</mesh><mesh position={[0, 0.45, -item.depth_m * 0.33]} castShadow><boxGeometry args={[item.width_m * 0.9, 0.5, item.depth_m * 0.25]} />{makeMaterial()}</mesh></group>;
  if (item.kind === 'shower') return <group position={[x, y, z]}><mesh position={[0, 0.035, 0]}><boxGeometry args={[item.width_m, 0.07, item.depth_m]} /><meshStandardMaterial color="#83bfc9" roughness={0.25} /></mesh><mesh position={[0, item.height_m / 2, 0]}><boxGeometry args={[item.width_m, item.height_m, item.depth_m]} /><meshStandardMaterial color={item.color} transparent opacity={0.15} roughness={0.15} /></mesh><mesh position={[0, item.height_m - 0.08, 0]}><boxGeometry args={[item.width_m, 0.08, item.depth_m]} /><meshStandardMaterial color="#b7d9df" transparent opacity={0.45} /></mesh></group>;
  if (item.kind === 'mirror') return <mesh position={[x, 1.55, z]}><boxGeometry args={[item.width_m, 0.72, 0.06]} /><meshStandardMaterial color={item.color} metalness={0.4} roughness={0.18} /></mesh>;
  if (item.kind === 'stairs') {
    const stepCount = 12;
    const stairRise = Math.min(2.7, item.height_m);
    const stairRun = Math.min(item.depth_m, room.length_m * 0.82);
    const stepRun = stairRun / stepCount;
    const stepRise = stairRise / stepCount;
    const stairWidth = Math.min(item.width_m, room.width_m * 0.74);
    const startX = -room.length_m / 2 + room.length_m * 0.09;
    const railAngle = Math.atan2(stairRise, stairRun);
    return <group>{Array.from({ length: stepCount }, (_, index) => <mesh key={`step-${index}`} position={[startX + stepRun * (index + 0.5), y + stepRise * (index + 1) / 2, 0]} castShadow receiveShadow><boxGeometry args={[stepRun + 0.015, stepRise * (index + 1), stairWidth]} />{makeMaterial()}</mesh>)}
      <mesh position={[0, y + stairRise - 0.09, 0]}><boxGeometry args={[Math.min(1.2, room.length_m * 0.3), 0.18, stairWidth]}/>{makeMaterial()}</mesh>
      {[-1, 1].map(side => <group key={side}>
        <mesh position={[startX + stairRun / 2, y + stairRise / 2 + 0.88, side * (stairWidth * 0.48)]} rotation={[0, 0, railAngle]} castShadow><boxGeometry args={[stairRun, 0.075, 0.075]} /><meshStandardMaterial color="#65452f" roughness={0.65} /></mesh>
        {Array.from({ length: 5 }, (_, index) => {
          const px = startX + stairRun * (index / 4);
          const py = y + stairRise * (index / 4) + 0.43;
          return <mesh key={index} position={[px, py, side * (stairWidth * 0.48)]} castShadow><boxGeometry args={[0.055, 0.85, 0.055]} /><meshStandardMaterial color="#76573d" roughness={0.7} /></mesh>;
        })}
      </group>)}
    </group>;
  }
  if (item.kind === 'stair_landing') return <group position={[x, y, z]}><mesh position={[0, 0.1, 0]} castShadow receiveShadow><boxGeometry args={[item.width_m, 0.2, item.depth_m]} />{makeMaterial()}</mesh><mesh position={[0, 0.55, -item.depth_m / 2]}><boxGeometry args={[item.width_m, 0.8, 0.06]} /><meshStandardMaterial color="#76573d" /></mesh></group>;
  return <mesh position={[x, y + item.height_m / 2, z]} castShadow receiveShadow><boxGeometry args={[item.width_m, item.height_m, item.depth_m]} />{makeMaterial()}</mesh>;
}

function WallMeshes({ room, wall, viewMode, colors, circularBoundary }: { room: Room; wall: Wall; viewMode: 'exterior' | 'interior'; colors: typeof PALETTES.natural; circularBoundary?: { center: [number, number]; radius: number; roomX: number; roomZ: number } }) {
  const horizontal = wall.side === 'north' || wall.side === 'south';
  const sideLength = horizontal ? room.length_m : room.width_m;
  const basePosition: [number, number, number] = wall.side === 'north' ? [0, 0, room.width_m / 2] : wall.side === 'south' ? [0, 0, -room.width_m / 2] : wall.side === 'east' ? [room.length_m / 2, 0, 0] : [-room.length_m / 2, 0, 0];
  if (circularBoundary) {
    const midpointX = circularBoundary.roomX + room.length_m / 2 + (wall.side === 'east' ? room.length_m / 2 : wall.side === 'west' ? -room.length_m / 2 : 0);
    const midpointZ = circularBoundary.roomZ + room.width_m / 2 + (wall.side === 'north' ? room.width_m / 2 : wall.side === 'south' ? -room.width_m / 2 : 0);
    if (Math.hypot(midpointX - circularBoundary.center[0], midpointZ - circularBoundary.center[1]) > circularBoundary.radius - 0.15) return null;
  }
  const thicknessSize = horizontal ? [0, 0, wall.thickness_m] as const : [wall.thickness_m, 0, 0] as const;
  const openings = wall.openings ?? [];
  const boundaries = [...new Set([0, sideLength, ...openings.flatMap(opening => [opening.offset_m, opening.offset_m + opening.width_m])])].sort((a, b) => a - b);
  const segments: { id: string; start: number; end: number; bottom: number; top: number }[] = [];
  for (let index = 0; index < boundaries.length - 1; index++) {
    const start = boundaries[index], end = boundaries[index + 1], middle = (start + end) / 2;
    const cuts = openings.filter(opening => middle >= opening.offset_m && middle <= opening.offset_m + opening.width_m).sort((a, b) => a.sill_height_m - b.sill_height_m);
    let bottom = 0;
    for (const cut of cuts) {
      if (cut.sill_height_m > bottom) segments.push({ id: `${index}-${bottom}`, start, end, bottom, top: cut.sill_height_m });
      bottom = Math.max(bottom, cut.sill_height_m + cut.height_m);
    }
    if (bottom < wall.height_m) segments.push({ id: `${index}-${bottom}`, start, end, bottom, top: wall.height_m });
  }
  const frame = 0.07;
  return <group>
    {segments.map(segment => {
      const along = (segment.start + segment.end) / 2 - sideLength / 2;
      const height = segment.top - segment.bottom;
      const position: [number, number, number] = horizontal ? [along, 0.16 + segment.bottom + height / 2, basePosition[2]] : [basePosition[0], 0.16 + segment.bottom + height / 2, along];
      const size: [number, number, number] = horizontal ? [segment.end - segment.start, height, wall.thickness_m] : [wall.thickness_m, height, segment.end - segment.start];
      if (horizontal) size[0] += thicknessSize[0]; else size[2] += thicknessSize[2];
      return <mesh key={segment.id} position={position} castShadow receiveShadow><boxGeometry args={size}/><meshStandardMaterial color={colors.wall} roughness={0.92} transparent={viewMode === 'interior'} opacity={viewMode === 'interior' ? 0.42 : 1}/></mesh>;
    })}
    {openings.map(opening => {
      const center = opening.offset_m + opening.width_m / 2 - sideLength / 2;
      const centerY = 0.16 + opening.sill_height_m + opening.height_m / 2;
      const normalShift = wall.thickness_m / 2 + 0.02;
      const x = wall.side === 'east' ? basePosition[0] + normalShift : wall.side === 'west' ? basePosition[0] - normalShift : center;
      const z = wall.side === 'north' ? basePosition[2] + normalShift : wall.side === 'south' ? basePosition[2] - normalShift : center;
      const jambs: [[number, number, number], [number, number, number]] = horizontal
        ? [[center - opening.width_m / 2 - frame / 2, centerY, z], [center + opening.width_m / 2 + frame / 2, centerY, z]]
        : [[x, centerY, center - opening.width_m / 2 - frame / 2], [x, centerY, center + opening.width_m / 2 + frame / 2]];
      const jambSize: [number, number, number] = horizontal ? [frame, opening.height_m + frame, wall.thickness_m + frame] : [wall.thickness_m + frame, opening.height_m + frame, frame];
      const lintelPosition: [number, number, number] = horizontal ? [center, 0.16 + opening.sill_height_m + opening.height_m + frame / 2, z] : [x, 0.16 + opening.sill_height_m + opening.height_m + frame / 2, center];
      const lintelSize: [number, number, number] = horizontal ? [opening.width_m + frame * 2, frame, wall.thickness_m + frame] : [wall.thickness_m + frame, frame, opening.width_m + frame * 2];
      const sillPosition: [number, number, number] = horizontal ? [center, 0.16 + opening.sill_height_m, z] : [x, 0.16 + opening.sill_height_m, center];
      const sillSize: [number, number, number] = horizontal ? [opening.width_m + frame * 2, frame, wall.thickness_m + frame] : [wall.thickness_m + frame, frame, opening.width_m + frame * 2];
      const glassPosition: [number, number, number] = horizontal ? [center, centerY, z] : [x, centerY, center];
      const glassSize: [number, number, number] = horizontal ? [Math.max(0.05, opening.width_m - frame * 2), Math.max(0.05, opening.height_m - frame * 2), 0.025] : [0.025, Math.max(0.05, opening.height_m - frame * 2), Math.max(0.05, opening.width_m - frame * 2)];
      return <group key={opening.id}>
        {jambs.map((position, index) => <mesh key={index} position={position} castShadow><boxGeometry args={jambSize}/><meshStandardMaterial color={colors.trim}/></mesh>)}
        <mesh position={lintelPosition} castShadow><boxGeometry args={lintelSize}/><meshStandardMaterial color={colors.trim}/></mesh>
        {opening.type === 'window' && <><mesh position={sillPosition} castShadow><boxGeometry args={sillSize}/><meshStandardMaterial color={colors.trim}/></mesh><mesh position={glassPosition}><boxGeometry args={glassSize}/><meshStandardMaterial color="#83bfca" transparent opacity={0.62} roughness={0.16} metalness={0.16}/></mesh>
          {horizontal ? <><mesh position={[center, centerY, z]}><boxGeometry args={[0.045, Math.max(0.1, opening.height_m - frame * 2), wall.thickness_m + 0.06]}/><meshStandardMaterial color={colors.trim}/></mesh><mesh position={[center, centerY, z]}><boxGeometry args={[Math.max(0.1, opening.width_m - frame * 2), 0.045, wall.thickness_m + 0.06]}/><meshStandardMaterial color={colors.trim}/></mesh></> : <><mesh position={[x, centerY, center]}><boxGeometry args={[wall.thickness_m + 0.06, Math.max(0.1, opening.height_m - frame * 2), 0.045]}/><meshStandardMaterial color={colors.trim}/></mesh><mesh position={[x, centerY, center]}><boxGeometry args={[wall.thickness_m + 0.06, 0.045, Math.max(0.1, opening.width_m - frame * 2)]}/><meshStandardMaterial color={colors.trim}/></mesh></>}
        </>}
        {opening.type === 'door' && <group position={horizontal ? [center, centerY, z] : [x, centerY, center]} rotation={[0, wall.side === 'north' || wall.side === 'east' ? 0.22 : -0.22, 0]}>
          <mesh castShadow receiveShadow><boxGeometry args={horizontal ? [opening.width_m * 0.92, opening.height_m * 0.94, 0.07] : [0.07, opening.height_m * 0.94, opening.width_m * 0.92]}/><meshStandardMaterial color={colors.door} roughness={0.72}/></mesh>
          <mesh position={horizontal ? [opening.width_m * 0.18, 0, 0.045] : [0.045, 0, opening.width_m * 0.18]}><sphereGeometry args={[0.045, 12, 10]}/><meshStandardMaterial color="#c7a968" metalness={0.75} roughness={0.25}/></mesh>
        </group>}
      </group>;
    })}
  </group>;
}

export default function RoomViewer({ rooms, selectedRoomId, onSelect, viewMode = 'exterior', palette = 'natural', darkTheme = false, metadata }: { rooms: Room[]; selectedRoomId: string | null; onSelect: (id: string) => void; viewMode?: 'exterior' | 'interior'; palette?: DesignPalette; darkTheme?: boolean; metadata?: Record<string, unknown> }) {
  const colors = PALETTES[palette];
  const buildingShape = String(metadata?.building_shape ?? 'rectangular');
  const roomPlacements = metadata?.room_placements as Record<string, { x_m: number; z_m: number }> | undefined;
  const footprintLength = Number(metadata?.footprint_length_m) || undefined;
  const footprintWidth = Number(metadata?.footprint_width_m) || undefined;
  const levelFootprints = metadata?.level_footprints as { length_m: number; width_m: number }[] | undefined;
  const layout = useMemo(() => {
    const groups = new Map<number, Room[]>();
    for (const room of rooms) {
      const order = room.level_order ?? 0;
      groups.set(order, [...(groups.get(order) ?? []), room]);
    }
    const arranged: { room: Room; x: number; z: number }[] = [];
    for (const [order, levelRooms] of [...groups.entries()].sort((a, b) => a[0] - b[0])) {
      const columnCount = Math.min(2, levelRooms.length);
      levelRooms.forEach((room, index) => {
        const columns = columnCount === 1 ? 1 : 2;
        const row = Math.floor(index / columns);
        const column = index % columns;
        const width = levelRooms[0]?.width_m ?? room.width_m;
        const elevation = room.elevation_m ?? order * 3;
        const placement = roomPlacements?.[room.id];
        arranged.push({ room: { ...room, elevation_m: elevation }, x: placement?.x_m ?? row * room.length_m, z: placement?.z_m ?? column * width });
      });
    }
    const length = Math.max(footprintLength ?? 0, 1, ...arranged.map(item => item.x + item.room.length_m));
    const width = Math.max(footprintWidth ?? 0, 1, ...arranged.map(item => item.z + item.room.width_m));
    const top = Math.max(3, ...arranged.map(item => (item.room.elevation_m ?? 0) + Math.max(2.4, ...(item.room.walls ?? []).map(wall => wall.height_m))));
    return { rooms: arranged, length, width, top };
  }, [rooms, roomPlacements, footprintLength, footprintWidth]);
  const siteFeatures = metadata?.site_features as { pool?: { length_m: number; width_m: number; depth_m: number }; lawn?: boolean } | undefined;
  const pool = siteFeatures?.pool;
  const topOrder = Math.max(0, ...layout.rooms.map(({ room }) => room.level_order ?? 0));
  const topRooms = layout.rooms.filter(({ room }) => (room.level_order ?? 0) === topOrder).map(item => item.room);
  const roof = topRooms.find(room => room.roof)?.roof ?? null;
  const roofLength = levelFootprints?.[topOrder]?.length_m ?? footprintLength ?? layout.length;
  const roofWidth = levelFootprints?.[topOrder]?.width_m ?? footprintWidth ?? layout.width;
  const sceneLength = layout.length + (pool ? pool.length_m + 2.4 : 0);
  const target: [number, number, number] = [sceneLength / 2, layout.top / 2, layout.width / 2];
  const cameraDistance = Math.max(sceneLength, layout.width, layout.top) * 0.98 + 4;
  const cameraPosition: [number, number, number] = [target[0] + cameraDistance * 0.72, target[1] + cameraDistance * 0.58, target[2] + cameraDistance * 0.72];
  return <Canvas shadows dpr={[1, 1.5]} gl={{ antialias: true }} camera={{ position: [9, 8, 10], fov: 36, near: 0.1, far: 2000 }}>
    <color attach="background" args={[darkTheme ? '#222925' : '#e8ebe5']} />
    <ambientLight intensity={0.82} />
    <hemisphereLight args={[darkTheme ? '#dce7e2' : '#fffaf0', darkTheme ? '#4d554d' : '#8b8878', 0.72]} />
    <directionalLight position={[8, 14, 9]} intensity={2.25} castShadow shadow-mapSize-width={2048} shadow-mapSize-height={2048} />
    <Grid position={[sceneLength / 2, -0.02, layout.width / 2]} args={[Math.max(30, sceneLength * 1.4), Math.max(30, layout.width * 1.4)]} cellSize={1} cellThickness={0.5} cellColor={darkTheme ? '#424d46' : '#ccd2c9'} sectionSize={5} sectionColor={darkTheme ? '#58645b' : '#bcc5b9'} fadeDistance={Math.max(30, sceneLength, layout.width)} />
    {footprintLength && footprintWidth && [...new Set(layout.rooms.map(({ room }) => room.level_order ?? 0))].map(order => {
      const level = layout.rooms.find(({ room }) => (room.level_order ?? 0) === order)?.room;
      const levelLength = levelFootprints?.[order]?.length_m ?? footprintLength;
      const levelWidth = levelFootprints?.[order]?.width_m ?? footprintWidth;
      return <mesh key={`floor-plate-${order}`} position={[levelLength / 2, (level?.elevation_m ?? order * 3) + 0.19, levelWidth / 2]} receiveShadow>{buildingShape === 'circular' ? <cylinderGeometry args={[Math.min(levelLength, levelWidth) / 2, Math.min(levelLength, levelWidth) / 2, 0.08, 64]} /> : <boxGeometry args={[levelLength, 0.08, levelWidth]} />}<meshStandardMaterial color={darkTheme ? '#333b35' : '#dad9cf'} roughness={0.88} transparent={viewMode === 'interior'} opacity={viewMode === 'interior' ? 0.32 : 1} depthWrite={viewMode !== 'interior'} /></mesh>;
    })}
    {footprintLength && footprintWidth && viewMode === 'exterior' && <mesh position={[footprintLength / 2, -0.015, footprintWidth / 2]} receiveShadow>{buildingShape === 'circular' ? <cylinderGeometry args={[Math.min(footprintLength, footprintWidth) / 2 + 0.17, Math.min(footprintLength, footprintWidth) / 2 + 0.17, 0.18, 64]} /> : <boxGeometry args={[footprintLength + 0.34, 0.18, footprintWidth + 0.34]} />}<meshStandardMaterial color={darkTheme ? '#69706b' : '#b6b5aa'} roughness={0.92} /></mesh>}
    {siteFeatures?.lawn && <><mesh position={[sceneLength / 2, -0.015, layout.width / 2]} receiveShadow><boxGeometry args={[sceneLength + 12, 0.12, layout.width + 12]} /><meshStandardMaterial color={colors.lawn} roughness={1} /></mesh>
      {[[ -layout.length * 0.35, -layout.width * 0.46 ], [layout.length * 0.35, -layout.width * 0.46 ], [-layout.length * 0.35, layout.width * 0.46], [layout.length * 0.35, layout.width * 0.46]].map(([x, z], index) => <group key={`landscape-tree-${index}`} position={[layout.length / 2 + x, 0.04, layout.width / 2 + z]}>
        <mesh position={[0, 1.05, 0]} castShadow><cylinderGeometry args={[0.11, 0.17, 2.1, 8]}/><meshStandardMaterial color="#70543b" roughness={0.95}/></mesh>
        <mesh position={[0, 2.45, 0]} castShadow><sphereGeometry args={[0.9, 12, 10]}/><meshStandardMaterial color={index % 2 ? '#6f8d63' : '#81996c'} roughness={1}/></mesh>
      </group>)}
    </>}
    {buildingShape === 'circular' && viewMode === 'interior' && [...new Set(layout.rooms.map(({ room }) => room.level_order ?? 0))].map(order => {
      const level = layout.rooms.find(({ room }) => (room.level_order ?? 0) === order)?.room;
      const levelLength = levelFootprints?.[order]?.length_m ?? footprintLength ?? layout.length;
      const levelWidth = levelFootprints?.[order]?.width_m ?? footprintWidth ?? layout.width;
      const radius = Math.min(levelLength, levelWidth) / 2;
      const elevation = level?.elevation_m ?? order * 3;
      return <mesh key={`round-interior-shell-${order}`} position={[levelLength / 2, elevation + 0.16 + Math.max(2.4, ...(level?.walls ?? []).map(wall => wall.height_m)) / 2, levelWidth / 2]}>
        <cylinderGeometry args={[radius, radius, Math.max(2.4, ...(level?.walls ?? []).map(wall => wall.height_m)), 64, 1, true]} />
        <meshStandardMaterial color={colors.wall} side={DoubleSide} transparent opacity={0.18} depthWrite={false} roughness={0.9} />
      </mesh>;
    })}
    {layout.rooms.map(({ room, x, z }) => <RoomMesh key={room.id} room={room} positionX={x} positionZ={z} selected={selectedRoomId === room.id} onSelect={() => onSelect(room.id)} viewMode={viewMode} colors={colors} buildingShape={buildingShape} showRoomRoof={false} circularCenter={[layout.length / 2, layout.width / 2]} circularRadius={Math.min(layout.length, layout.width) / 2} />)}
    {roof && viewMode === 'exterior' && buildingShape !== 'circular' && <BuildingRoof length={roofLength} width={roofWidth} baseY={layout.top + 0.16} roof={roof} colors={colors} />}
    {buildingShape === 'circular' && viewMode === 'exterior' && [...new Set(layout.rooms.map(({ room }) => room.level_order ?? 0))].map(order => {
      const levelRooms = layout.rooms.filter(({ room }) => (room.level_order ?? 0) === order).map(item => item.room);
      const rise = Math.max(2.4, ...levelRooms.flatMap(room => (room.walls ?? []).map(wall => wall.height_m)));
      const radius = Math.min(layout.length, layout.width) / 2;
      const elevation = levelRooms[0]?.elevation_m ?? order * 3;
      return <group key={`round-shell-${order}`}>
        <mesh position={[layout.length / 2, elevation + 0.16 + rise / 2, layout.width / 2]} castShadow receiveShadow><cylinderGeometry args={[radius, radius, rise, 48, 1, true]} /><meshStandardMaterial color={colors.wall} side={DoubleSide} roughness={0.9} /></mesh>
        {Array.from({ length: 8 }, (_, index) => {
          const angle = (index / 8) * Math.PI * 2;
          const cx = layout.length / 2 + Math.sin(angle) * (radius + 0.015);
          const cz = layout.width / 2 + Math.cos(angle) * (radius + 0.015);
          return <group key={`round-window-${order}-${index}`} position={[cx, elevation + 1.48, cz]} rotation={[0, angle, 0]}>
            <mesh castShadow><boxGeometry args={[1.25, 1.2, 0.09]} /><meshStandardMaterial color={colors.trim} /></mesh>
            <mesh position={[0, 0, 0.055]}><boxGeometry args={[1.05, 0.98, 0.025]} /><meshStandardMaterial color="#83bfca" transparent opacity={0.7} roughness={0.2} /></mesh>
          </group>;
        })}
        {order === 0 && <group position={[layout.length / 2, elevation + 1.03, layout.width / 2 + radius + 0.04]}><mesh><boxGeometry args={[0.95, 2.05, 0.1]} /><meshStandardMaterial color={colors.trim} /></mesh></group>}
      </group>;
    })}
    {buildingShape === 'circular' && viewMode === 'exterior' && (() => {
      const radius = Math.min(layout.length, layout.width) / 2 + 0.35;
      const topOrder = Math.max(...layout.rooms.map(({ room }) => room.level_order ?? 0));
      const topRoom = layout.rooms.find(({ room }) => (room.level_order ?? 0) === topOrder)?.room;
      const topHeight = Math.max(2.4, ...(topRoom?.walls ?? []).map(wall => wall.height_m));
      const roof = topRoom?.roof;
      return roof ? <mesh position={[layout.length / 2, (topRoom?.elevation_m ?? topOrder * 3) + 0.16 + topHeight + (roof.type === 'gable' ? radius * 0.22 : 0.12) / 2, layout.width / 2]} castShadow receiveShadow>
        {roof.type === 'gable' ? <coneGeometry args={[radius, radius * 0.22, 48]} /> : <cylinderGeometry args={[radius, radius, 0.24, 48]} />}
        <meshStandardMaterial color={colors.roof} roughness={0.88} />
      </mesh> : null;
    })()}
    {pool && <group position={[layout.length + pool.length_m / 2 + 1.2, siteFeatures?.lawn ? 0.08 : 0, layout.width / 2]}>
        <mesh position={[0, -pool.depth_m / 2, 0]} receiveShadow><boxGeometry args={[pool.length_m, pool.depth_m, pool.width_m]} /><meshStandardMaterial color="#d2c8b6" roughness={0.85} /></mesh>
        <mesh position={[0, 0.015, 0]}><boxGeometry args={[pool.length_m - 0.18, 0.035, pool.width_m - 0.18]} /><meshStandardMaterial color="#4a8992" roughness={0.18} /></mesh>
        <mesh position={[0, 0.04, 0]}><boxGeometry args={[pool.length_m - 0.35, 0.025, pool.width_m - 0.35]} /><meshStandardMaterial color="#65c3d1" transparent opacity={0.82} roughness={0.12} /></mesh>
        <mesh position={[0, 0.02, -(pool.width_m + 0.6) / 2]}><boxGeometry args={[pool.length_m + 0.6, 0.16, 0.3]} /><meshStandardMaterial color="#c8c0ad" roughness={0.9} /></mesh>
        <mesh position={[0, 0.02, (pool.width_m + 0.6) / 2]}><boxGeometry args={[pool.length_m + 0.6, 0.16, 0.3]} /><meshStandardMaterial color="#c8c0ad" roughness={0.9} /></mesh>
        <mesh position={[-(pool.length_m + 0.6) / 2, 0.02, 0]}><boxGeometry args={[0.3, 0.16, pool.width_m]} /><meshStandardMaterial color="#c8c0ad" roughness={0.9} /></mesh>
        <mesh position={[(pool.length_m + 0.6) / 2, 0.02, 0]}><boxGeometry args={[0.3, 0.16, pool.width_m]} /><meshStandardMaterial color="#c8c0ad" roughness={0.9} /></mesh>
    </group>}
    <OrbitControls makeDefault target={target} />
    <CameraSetup position={cameraPosition} target={target} />
  </Canvas>;
}
