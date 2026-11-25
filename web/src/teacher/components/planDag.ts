import type { PlanDependencyView, PlanNodeView } from '@/api/planVersions'

export const COLLAPSE_THRESHOLD = 30
export const COLLAPSED_VISIBLE_COUNT = 10

export interface PlanNodeCard {
  nodeId: string
  nodeRef: string
  title: string | null
  inDegree: number
  outDegree: number
  topoIndex: number
  layerIndex: number
}

export interface PlanDependencyEdgeView {
  fromNode: string
  toNode: string
  fromLabel: string
  toLabel: string
  cycle: boolean
}

export interface PlanDagResult {
  cards: ReadonlyArray<PlanNodeCard>
  edges: ReadonlyArray<PlanDependencyEdgeView>
  cycle: boolean
  danglingCount: number
  duplicateCount: number
  duplicateEdgeCount: number
  invalidCount: number
  executionOrderApplied: boolean
}

export interface PlanDagSelection {
  visibleCards: ReadonlyArray<PlanNodeCard>
  collapsible: boolean
  showExpand: boolean
  showCollapse: boolean
}

interface PreparedNode {
  nodeId: string
  nodeRef: string
  title: string | null
  originalIndex: number
}

interface PreparedEdge {
  from: string
  to: string
}

function emptyResult(invalidCount = 0): PlanDagResult {
  return {
    cards: [],
    edges: [],
    cycle: false,
    danglingCount: 0,
    duplicateCount: 0,
    duplicateEdgeCount: 0,
    invalidCount,
    executionOrderApplied: false
  }
}

function isUsableExecutionOrder(
  order: ReadonlyArray<string> | undefined,
  indexById: ReadonlyMap<string, number>
): order is ReadonlyArray<string> {
  if (!Array.isArray(order) || order.length !== indexById.size) {
    return false
  }
  const seen = new Set<string>()
  for (const item of order) {
    if (typeof item !== 'string' || !indexById.has(item) || seen.has(item)) {
      return false
    }
    seen.add(item)
  }
  return true
}

function prepareNodes(nodes: ReadonlyArray<PlanNodeView>): {
  prepared: PreparedNode[]
  invalidCount: number
  duplicateCount: number
} {
  const prepared: PreparedNode[] = []
  const seen = new Set<string>()
  let invalidCount = 0
  let duplicateCount = 0

  nodes.forEach((node, index) => {
    const nodeId = typeof node.nodeId === 'string' ? node.nodeId : ''
    if (nodeId.trim() === '') {
      invalidCount += 1
      return
    }
    if (seen.has(nodeId)) {
      duplicateCount += 1
      return
    }
    seen.add(nodeId)
    prepared.push({
      nodeId,
      nodeRef: typeof node.nodeRef === 'string' ? node.nodeRef : '',
      title: typeof node.title === 'string' ? node.title : null,
      originalIndex: index
    })
  })

  return { prepared, invalidCount, duplicateCount }
}

function prepareEdges(
  dependencies: ReadonlyArray<PlanDependencyView>,
  indexById: ReadonlyMap<string, number>
): {
  edges: PreparedEdge[]
  danglingCount: number
  duplicateEdgeCount: number
} {
  const edges: PreparedEdge[] = []
  const seen = new Set<string>()
  let danglingCount = 0
  let duplicateEdgeCount = 0

  for (const dependency of dependencies) {
    const from = typeof dependency.fromNode === 'string' ? dependency.fromNode : ''
    const to = typeof dependency.toNode === 'string' ? dependency.toNode : ''
    if (!indexById.has(from) || !indexById.has(to)) {
      danglingCount += 1
      continue
    }
    const key = `${from}\u0000${to}`
    if (seen.has(key)) {
      duplicateEdgeCount += 1
      continue
    }
    seen.add(key)
    edges.push({ from, to })
  }

  return { edges, danglingCount, duplicateEdgeCount }
}

export function buildPlanDag(
  nodes: ReadonlyArray<PlanNodeView>,
  dependencies: ReadonlyArray<PlanDependencyView>,
  executionOrder?: ReadonlyArray<string>
): PlanDagResult {
  const { prepared, invalidCount, duplicateCount } = prepareNodes(nodes)
  if (prepared.length === 0) {
    return emptyResult(invalidCount)
  }

  const indexById = new Map<string, number>()
  prepared.forEach((node, index) => indexById.set(node.nodeId, index))

  const {
    edges: preparedEdges,
    danglingCount,
    duplicateEdgeCount
  } = prepareEdges(dependencies, indexById)

  const nodeCount = prepared.length
  const inDegree = new Array<number>(nodeCount).fill(0)
  const outDegree = new Array<number>(nodeCount).fill(0)
  const adjacency: string[][] = prepared.map(() => [])

  for (const edge of preparedEdges) {
    const fromIndex = indexById.get(edge.from)
    const toIndex = indexById.get(edge.to)
    if (fromIndex === undefined || toIndex === undefined) {
      continue
    }
    outDegree[fromIndex] += 1
    inDegree[toIndex] += 1
    adjacency[fromIndex].push(edge.to)
  }

  const layerOf = new Array<number>(nodeCount).fill(0)
  const topoOf = new Array<number>(nodeCount).fill(0)
  let cycle = false
  let executionOrderApplied = false
  let cycleNodeIds = new Set<string>()

  if (isUsableExecutionOrder(executionOrder, indexById)) {
    executionOrderApplied = true
    executionOrder.forEach((nodeId, index) => {
      const nodeIndex = indexById.get(nodeId)
      if (nodeIndex !== undefined) {
        layerOf[nodeIndex] = 1
        topoOf[nodeIndex] = index + 1
      }
    })
  } else {
    const remaining = inDegree.slice()
    let frontier: number[] = []
    for (let index = 0; index < nodeCount; index += 1) {
      if (remaining[index] === 0) {
        frontier.push(index)
      }
    }
    frontier.sort((a, b) => a - b)

    const ordered: number[] = []
    let layerIndex = 1
    while (frontier.length > 0) {
      const current = frontier
      frontier = []
      for (const index of current) {
        layerOf[index] = layerIndex
        ordered.push(index)
      }
      const nextLayer = new Set<number>()
      for (const index of current) {
        for (const targetId of adjacency[index]) {
          const targetIndex = indexById.get(targetId)
          if (targetIndex === undefined) {
            continue
          }
          remaining[targetIndex] -= 1
          if (remaining[targetIndex] === 0) {
            nextLayer.add(targetIndex)
          }
        }
      }
      frontier = [...nextLayer].sort((a, b) => a - b)
      layerIndex += 1
    }

    if (ordered.length < nodeCount) {
      cycle = true
      const settled = new Set(ordered)
      cycleNodeIds = new Set(
        prepared
          .filter((_node, index) => !settled.has(index))
          .map((node) => node.nodeId)
      )
      const flatOrder = prepared
        .map((_node, index) => index)
        .sort((a, b) => {
          const left = prepared[a].nodeId
          const right = prepared[b].nodeId
          if (left < right) return -1
          if (left > right) return 1
          return a - b
        })
      flatOrder.forEach((index, position) => {
        layerOf[index] = 1
        topoOf[index] = position + 1
      })
    } else {
      ordered.forEach((index, position) => {
        topoOf[index] = position + 1
      })
    }
  }

  const labelCount = new Map<string, number>()
  for (const node of prepared) {
    const label = node.nodeRef.trim() === '' ? node.nodeId : node.nodeRef
    labelCount.set(label, (labelCount.get(label) ?? 0) + 1)
  }

  const labelOf = (nodeId: string): string => {
    const index = indexById.get(nodeId)
    if (index === undefined) {
      return nodeId
    }
    const node = prepared[index]
    const base = node.nodeRef.trim() === '' ? node.nodeId : node.nodeRef
    return (labelCount.get(base) ?? 0) > 1
      ? `${base}（id: ${node.nodeId}）`
      : base
  }

  const edges: PlanDependencyEdgeView[] = preparedEdges.map((edge) => ({
    fromNode: edge.from,
    toNode: edge.to,
    fromLabel: labelOf(edge.from),
    toLabel: labelOf(edge.to),
    cycle: cycle && cycleNodeIds.has(edge.from) && cycleNodeIds.has(edge.to)
  }))

  const cards: PlanNodeCard[] = prepared.map((node, index) => ({
    nodeId: node.nodeId,
    nodeRef: node.nodeRef,
    title: node.title,
    inDegree: inDegree[index],
    outDegree: outDegree[index],
    topoIndex: topoOf[index],
    layerIndex: layerOf[index]
  }))
  cards.sort((left, right) => left.topoIndex - right.topoIndex)

  return {
    cards,
    edges,
    cycle,
    danglingCount,
    duplicateCount,
    duplicateEdgeCount,
    invalidCount,
    executionOrderApplied
  }
}

export function selectVisibleCards(
  result: PlanDagResult,
  expanded: boolean
): PlanDagSelection {
  const collapsible = result.cards.length > COLLAPSE_THRESHOLD
  if (!collapsible) {
    return {
      visibleCards: result.cards,
      collapsible: false,
      showExpand: false,
      showCollapse: false
    }
  }
  if (expanded) {
    return {
      visibleCards: result.cards,
      collapsible: true,
      showExpand: false,
      showCollapse: true
    }
  }
  return {
    visibleCards: result.cards.slice(0, COLLAPSED_VISIBLE_COUNT),
    collapsible: true,
    showExpand: true,
    showCollapse: false
  }
}