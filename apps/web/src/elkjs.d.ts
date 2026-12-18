declare module "elkjs/lib/elk.bundled.js" {
  type ElkNode = {
    id: string;
    width?: number;
    height?: number;
    x?: number;
    y?: number;
    children?: ElkNode[];
    edges?: { id: string; sources: string[]; targets: string[] }[];
    layoutOptions?: Record<string, string>;
  };
  export default class ELK {
    layout(graph: ElkNode): Promise<ElkNode>;
  }
}

declare module "elkjs/lib/elk-api.js" {
  type ElkNode = {
    id: string;
    width?: number;
    height?: number;
    x?: number;
    y?: number;
    children?: ElkNode[];
    edges?: { id: string; sources: string[]; targets: string[] }[];
    layoutOptions?: Record<string, string>;
  };
  export default class ElkApi {
    constructor(opts: { workerFactory: (url?: string) => Worker });
    layout(graph: ElkNode): Promise<ElkNode>;
  }
}
