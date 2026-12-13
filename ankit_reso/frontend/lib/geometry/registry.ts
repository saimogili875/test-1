import proto1 from './diagrams/PROTO-CIRCLE-01.json';
import proto2 from './diagrams/PROTO-CIRCLE-02.json';
import proto3 from './diagrams/PROTO-CIRCLE-03.json';
import proto4 from './diagrams/PROTO-CIRCLE-04.json';
import proto5 from './diagrams/PROTO-CIRCLE-05.json';
import aod1 from './diagrams/PROTO-AOD-01.json';
import aod2 from './diagrams/PROTO-AOD-02.json';
import aod3 from './diagrams/PROTO-AOD-03.json';
import aod4 from './diagrams/PROTO-AOD-04.json';
import aod5 from './diagrams/PROTO-AOD-05.json';
import conic1 from './diagrams/PROTO-CONIC-01.json';
import conic2 from './diagrams/PROTO-CONIC-02.json';
import conic3 from './diagrams/PROTO-CONIC-03.json';
import conic4 from './diagrams/PROTO-CONIC-04.json';
import conic5 from './diagrams/PROTO-CONIC-05.json';
import de1 from './diagrams/PROTO-DE-01.json';
import de2 from './diagrams/PROTO-DE-02.json';
import de3 from './diagrams/PROTO-DE-03.json';
import de4 from './diagrams/PROTO-DE-04.json';
import de5 from './diagrams/PROTO-DE-05.json';
import type { GeometryDiagramSpec } from './types';

export const GEOMETRY_DIAGRAM_REGISTRY = new Map<string, GeometryDiagramSpec>([
  ['PROTO-CIRCLE-01', proto1 as unknown as GeometryDiagramSpec],
  ['PROTO-CIRCLE-02', proto2 as unknown as GeometryDiagramSpec],
  ['PROTO-CIRCLE-03', proto3 as unknown as GeometryDiagramSpec],
  ['PROTO-CIRCLE-04', proto4 as unknown as GeometryDiagramSpec],
  ['PROTO-CIRCLE-05', proto5 as unknown as GeometryDiagramSpec],
  ['PROTO-AOD-01', aod1 as unknown as GeometryDiagramSpec],
  ['PROTO-AOD-02', aod2 as unknown as GeometryDiagramSpec],
  ['PROTO-AOD-03', aod3 as unknown as GeometryDiagramSpec],
  ['PROTO-AOD-04', aod4 as unknown as GeometryDiagramSpec],
  ['PROTO-AOD-05', aod5 as unknown as GeometryDiagramSpec],
  ['PROTO-CONIC-01', conic1 as unknown as GeometryDiagramSpec],
  ['PROTO-CONIC-02', conic2 as unknown as GeometryDiagramSpec],
  ['PROTO-CONIC-03', conic3 as unknown as GeometryDiagramSpec],
  ['PROTO-CONIC-04', conic4 as unknown as GeometryDiagramSpec],
  ['PROTO-CONIC-05', conic5 as unknown as GeometryDiagramSpec],
  ['PROTO-DE-01', de1 as unknown as GeometryDiagramSpec],
  ['PROTO-DE-02', de2 as unknown as GeometryDiagramSpec],
  ['PROTO-DE-03', de3 as unknown as GeometryDiagramSpec],
  ['PROTO-DE-04', de4 as unknown as GeometryDiagramSpec],
  ['PROTO-DE-05', de5 as unknown as GeometryDiagramSpec],
]);

export function getGeometryDiagramSpec(diagramId: string): GeometryDiagramSpec | undefined {
  return GEOMETRY_DIAGRAM_REGISTRY.get(diagramId);
}
