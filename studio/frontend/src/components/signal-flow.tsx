import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import {
  Background,
  BackgroundVariant,
  Handle,
  Panel,
  Position,
  ReactFlow,
  ReactFlowProvider,
  MarkerType,
  useNodesState,
  useReactFlow,
  type Edge,
  type Node,
  type NodeProps,
  type NodeTypes,
} from "@xyflow/react"
import {
  ActivityIcon,
  AudioLinesIcon,
  BluetoothIcon,
  BoxIcon,
  CrosshairIcon,
  GitBranchIcon,
  LayersIcon,
  GitMergeIcon,
  LayoutGridIcon,
  Maximize2Icon,
  MinusIcon,
  PlusIcon,
  SlidersHorizontalIcon,
  SparklesIcon,
  SpeakerIcon,
  Volume2Icon,
} from "lucide-react"

import { Button } from "@/components/ui/button"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { t, useI18n } from "@/i18n"
import { diffByNode, isSharedNode, type NodeDiff } from "@/lib/diff"
import { formatSigned } from "@/lib/format"
import { computeTopologyLayout, mediaPipelineNodeIds, mergePositions, type PipelineBandLayout } from "@/lib/layout"
import { branchEdgeColor, nodeLabel, nodeMetaFor, resolveNodeConfig, type Branch, type NodeCategory } from "@/lib/nodes"
import type { StudioDocument, UiState } from "@/lib/types"
import { cn } from "@/lib/utils"
import { selectDisplayedBaseline, selectDisplayedDocument, useStudioStore } from "@/store/studio"

type SignalNodeData = {
  label: string
  subtitle: string
  branch: Branch
  category: NodeCategory
  editable: boolean
  modified: boolean
  selected: boolean
  shared: boolean
  fullTitle: string
}

type SignalFlowNode = Node<SignalNodeData, "signal">
type LaneLabelFlowNode = Node<{ title: string }, "laneLabel">
type CanvasFlowNode = SignalFlowNode | LaneLabelFlowNode

function iconForCategory(category: NodeCategory) {
  switch (category) {
    case "source":
      return BluetoothIcon
    case "mixer":
      return AudioLinesIcon
    case "eq":
      return SlidersHorizontalIcon
    case "split":
      return GitBranchIcon
    case "merge":
      return GitMergeIcon
    case "gain":
      return Volume2Icon
    case "dynamic":
      return ActivityIcon
    case "effect":
      return SparklesIcon
    case "output":
      return SpeakerIcon
    default:
      return BoxIcon
  }
}

function branchChipClass(branch: Branch, editable: boolean) {
  if (branch === "high") {
    return editable
      ? "border-primary/30 bg-primary/10 text-primary"
      : "border-primary/20 bg-primary/5 text-primary/80"
  }
  if (branch === "low") {
    return editable
      ? "border-chart-3/35 bg-chart-3/10 text-chart-3"
      : "border-chart-3/20 bg-chart-3/5 text-chart-3/80"
  }
  return "border-border bg-muted text-muted-foreground"
}

function SignalNodeView({ data }: NodeProps<SignalFlowNode>) {
  const { t } = useI18n()
  const Icon = iconForCategory(data.category)
  return (
    <div
      title={data.fullTitle}
      data-selected={data.selected || undefined}
      data-editable={data.editable || undefined}
      className={cn(
        "group relative flex h-[46px] w-[148px] items-center gap-2 rounded-md border bg-card px-2 transition-colors",
        data.selected
          ? "border-primary ring-1 ring-primary/30"
          : "border-border/85 hover:border-muted-foreground/45"
      )}
    >
      <Handle
        type="target"
        position={Position.Left}
        isConnectable={false}
        className="!left-[-4px] !size-[7px] !border-background !bg-muted-foreground/70"
      />
      <div
        className={cn(
          "flex size-5 shrink-0 items-center justify-center rounded border",
          branchChipClass(data.branch, data.editable)
        )}
      >
        <Icon className="size-3" />
      </div>
      <div className="flex min-w-0 flex-1 flex-col justify-center gap-0.5">
        <div className="flex items-center gap-1">
          <span
            className={cn(
              "truncate text-[10.5px] leading-none font-semibold tracking-tight",
              data.selected ? "text-primary" : "text-foreground/95",
              !data.editable && !data.selected && "text-foreground/75"
            )}
          >
            {data.label}
          </span>
          {data.modified ? (
            <span className="size-1.5 shrink-0 rounded-full bg-primary" aria-label={t("signal.modifiedAria")} />
          ) : null}
        </div>
        <span className="truncate text-[8.5px] leading-none text-muted-foreground">
          {data.subtitle}
        </span>
      </div>
      <Handle
        type="source"
        position={Position.Right}
        isConnectable={false}
        className="!right-[-4px] !size-[7px] !border-background !bg-muted-foreground/70"
      />
    </div>
  )
}

function LaneLabelView({ data }: NodeProps<LaneLabelFlowNode>) {
  return (
    <div className="pointer-events-none select-none flex items-center gap-2 whitespace-nowrap">
      <span className="rounded-md border border-primary/25 bg-primary/10 px-2 py-0.5 text-[10.5px] font-semibold tracking-wide text-primary/90">
        {data.title}
      </span>
      <span className="h-px w-16 bg-border/70" />
    </div>
  )
}

const nodeTypes: NodeTypes = { signal: SignalNodeView, laneLabel: LaneLabelView }

function buildNodes(
  doc: StudioDocument,
  ui: UiState,
  diffsByNode: Map<string, NodeDiff[]>,
  visibleIds: Set<string>,
  bands: PipelineBandLayout[]
): CanvasFlowNode[] {
  const positions = mergePositions(doc, ui.nodePositions)
  const labels: LaneLabelFlowNode[] = bands
    .filter((band) => band.nodeIds.some((id) => visibleIds.has(id)))
    .map((band) => ({
      id: `band-label-${band.id}`,
      type: "laneLabel",
      position: positions[band.nodeIds[0]]
        ? { x: band.position.x, y: band.position.y }
        : band.position,
      data: { title: band.title },
      draggable: false,
      connectable: false,
      selectable: false,
      focusable: false,
      zIndex: -1,
    }))

  const signalNodes: SignalFlowNode[] = doc.topology.nodes.filter((node) => visibleIds.has(node.id)).map((node) => {
    const meta = nodeMetaFor(node)
    const view = resolveNodeConfig(doc, node, ui.mode)
    const editable = view.config !== null
    const nodeDiffs = diffsByNode.get(node.id) ?? []
    const changeRows = nodeDiffs.reduce((sum, diff) => sum + diff.rows.length, 0)
    const shared = isSharedNode(node, doc.modes)
    let subtitle = meta.role
    if (view.kind === "eq" && view.config) {
      subtitle =
        changeRows > 0
          ? t("signal.modifiedCount", { count: changeRows, gain: formatSigned(view.config.global_gain, 1) })
          : t("signal.globalGain", { gain: formatSigned(view.config.global_gain, 1) })
    } else if (view.kind === "vbass" && view.config) {
      const stateText = view.config.is_bypass ? t("vbass.off") : t("vbass.on")
      subtitle = changeRows > 0 ? t("signal.modifiedWithState", { count: changeRows, state: stateText }) : stateText
    }
    const fullTitle = [
      `${nodeLabel(node)} · ${meta.role}`,
      editable
        ? t("signal.summaryLine", {
            scope: shared ? t("signal.sharedConfig") : t("signal.perModeConfig"),
            subtitle,
          })
        : t("signal.readOnlyNodeTitle"),
    ]
      .filter(Boolean)
      .join("\n")
    return {
      id: node.id,
      type: "signal",
      position: positions[node.id] ?? { x: 0, y: 0 },
      draggable: false,
      connectable: false,
      selectable: false,
      focusable: false,
      data: {
        label: nodeLabel(node),
        subtitle,
        branch: meta.branch,
        category: meta.category,
        editable,
        modified: changeRows > 0,
        selected: node.id === ui.selectedNodeId,
        shared,
        fullTitle,
      },
    }
  })
  return [...labels, ...signalNodes]
}

function buildEdges(
  doc: StudioDocument,
  selectedNodeId: string | null,
  visibleIds: Set<string>
): { edges: Edge[]; hiddenCount: number } {
  const nodeById = new Map(doc.topology.nodes.map((node) => [node.id, node]))
  const drawnPairs = new Set<string>()
  let hiddenCount = 0
  const edges: Edge[] = []
  doc.topology.edges.forEach((edge, index) => {
    const source = nodeById.get(edge.source)
    const target = nodeById.get(edge.target)
    if (!source || !target) {
      hiddenCount += 1
      return
    }
    if (!visibleIds.has(edge.source) || !visibleIds.has(edge.target)) return
    // Document preserves every physical link (per pipeline/port/order), while
    // the canvas draws each visual (source, target) pair once.
    const pairKey = `${edge.source}→${edge.target}`
    if (drawnPairs.has(pairKey)) return
    drawnPairs.add(pairKey)
    const sourceBranch = nodeMetaFor(source).branch
    const targetBranch = nodeMetaFor(target).branch
    const branch = targetBranch === "common" && sourceBranch !== "common" ? sourceBranch : targetBranch
    const highlighted = selectedNodeId === edge.source || selectedNodeId === edge.target
    const color = highlighted ? "var(--primary)" : branchEdgeColor(branch)
    edges.push({
      id: `edge-${index}-${edge.source}-${edge.target}`,
      source: edge.source,
      target: edge.target,
      type: "default",
      selectable: false,
      focusable: false,
      style: {
        stroke: color,
        strokeWidth: highlighted ? 1.9 : 1.4,
        strokeOpacity: highlighted ? 0.95 : 0.62,
      },
      markerEnd: {
        type: MarkerType.ArrowClosed,
        width: 13,
        height: 13,
        color,
      },
    })
  })
  return { edges, hiddenCount }
}

function SignalFlowCanvas({ diffs }: { diffs: NodeDiff[] }) {
  const { t, locale } = useI18n()
  const doc = useStudioStore(selectDisplayedDocument)
  const baseline = useStudioStore(selectDisplayedBaseline)
  const ui = useStudioStore((state) => state.ui)
  const selectNode = useStudioStore((state) => state.selectNode)
  const resetLayout = useStudioStore((state) => state.resetLayout)
  const { fitView, zoomIn, zoomOut, setViewport } = useReactFlow()
  const [nodes, setNodes, onNodesChange] = useNodesState<CanvasFlowNode>([])
  const containerRef = useRef<HTMLDivElement>(null)
  const fitPending = useRef<number | null>(null)
  const firstFitRef = useRef(true)
  const prevSelectedRef = useRef<string | null>(ui.selectedNodeId)
  const [showAllNodes, setShowAllNodes] = useState(false)

  const diffsByNode = useMemo(() => diffByNode(diffs), [diffs])
  const bands = useMemo(
    () => (doc ? computeTopologyLayout(doc).bands : []),
    // Band titles are localized, so recompute when the locale changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [doc, locale]
  )
  const mediaIds = useMemo(() => (doc ? mediaPipelineNodeIds(doc) : new Set<string>()), [doc])
  const visibleIds = useMemo(() => {
    if (!doc) return new Set<string>()
    if (showAllNodes || mediaIds.size === 0) return new Set(doc.topology.nodes.map((node) => node.id))
    return mediaIds
  }, [doc, showAllNodes, mediaIds])
  const visibleNodeCount = visibleIds.size

  const topologyNodesRef = doc?.topology.nodes
  const topologyEdgesRef = doc?.topology.edges
  const fitOverview = useCallback(
    (duration = 260) => {
      void fitView({ padding: 0.14, duration, minZoom: 0.2 })
    },
    [fitView]
  )
  const focusSelectedNode = useCallback(
    (duration = 220) => {
      const currentDoc = useStudioStore.getState().document
      const el = containerRef.current
      if (!currentDoc || !el) return
      const { width, height } = el.getBoundingClientRect()
      if (width <= 0 || height <= 0) return
      const storeUi = useStudioStore.getState().ui
      const positions = mergePositions(currentDoc, storeUi.nodePositions)
      const selected =
        storeUi.selectedNodeId &&
        visibleIds.has(storeUi.selectedNodeId) &&
        positions[storeUi.selectedNodeId]
          ? storeUi.selectedNodeId
          : currentDoc.topology.nodes.find((node) => visibleIds.has(node.id))?.id ??
            currentDoc.topology.nodes[0]?.id
      const point = selected ? positions[selected] : undefined
      if (!point) {
        fitOverview(duration)
        return
      }
      // Readable default zoom (~1x card size) with upstream/downstream context visible.
      const zoom = 0.95
      void setViewport(
        {
          x: width / 2 - (point.x + 74) * zoom,
          y: height / 2 - (point.y + 23) * zoom,
          zoom,
        },
        { duration }
      )
    },
    [visibleIds, fitOverview, setViewport]
  )

  const { edges, hiddenCount } = useMemo(() => {
    if (!doc) return { edges: [] as Edge[], hiddenCount: 0 }
    return buildEdges(doc, ui.selectedNodeId, visibleIds)
  }, [doc, ui.selectedNodeId, visibleIds])

  useEffect(() => {
    if (!doc || !baseline) return
    setNodes(buildNodes(doc, ui, diffsByNode, visibleIds, bands))
    // Positions and diffs are captured through the current store snapshot.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc, baseline, ui.mode, ui.selectedNodeId, ui.nodePositions, diffsByNode, visibleIds, bands, setNodes, locale])

  useEffect(() => {
    if (!topologyNodesRef) return
    if (fitPending.current !== null) cancelAnimationFrame(fitPending.current)
    const instant = firstFitRef.current
    firstFitRef.current = false
    fitPending.current = requestAnimationFrame(() => {
      fitPending.current = null
      focusSelectedNode(instant ? 0 : 200)
    })
    return () => {
      if (fitPending.current !== null) cancelAnimationFrame(fitPending.current)
      fitPending.current = null
    }
  }, [topologyNodesRef, topologyEdgesRef, visibleIds, focusSelectedNode])

  // Selecting a node (rail, canvas or editor shortcut) centers and zooms to it.
  useEffect(() => {
    const prevSelected = prevSelectedRef.current
    prevSelectedRef.current = ui.selectedNodeId
    if (!doc || !ui.selectedNodeId || prevSelected === ui.selectedNodeId) return
    if (!visibleIds.has(ui.selectedNodeId)) {
      setShowAllNodes(true)
    }
    const raf = requestAnimationFrame(() => focusSelectedNode(220))
    return () => cancelAnimationFrame(raf)
  }, [doc, ui.selectedNodeId, visibleIds, focusSelectedNode])

  if (!doc) return null

  const handleResetLayout = () => {
    resetLayout()
    window.setTimeout(() => focusSelectedNode(220), 40)
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-[#0b0e12]">
      <div className="flex h-9 shrink-0 items-center justify-between gap-3 border-b border-border/80 bg-card/45 px-3">
        <div className="flex min-w-0 items-center gap-2">
          <GitBranchIcon className="size-3.5 text-primary" />
          <span className="text-xs font-semibold tracking-tight text-foreground">{t("signal.title")}</span>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {hiddenCount > 0 ? (
            <span
              className="hidden text-[10px] text-muted-foreground lg:inline"
              title={t("signal.hiddenEdgesTitle")}
            >
              {t("signal.hiddenEdges", { count: hiddenCount })}
            </span>
          ) : null}
          <span className="text-[11px] text-muted-foreground tabular-nums">
            {showAllNodes || visibleNodeCount === doc.topology.nodes.length
              ? t("signal.nodeCountSummary", { nodes: visibleNodeCount, edges: edges.length })
              : t("signal.mediaNodeCountSummary", {
                  nodes: visibleNodeCount,
                  edges: edges.length,
                  total: doc.topology.nodes.length,
                })}
          </span>
          <Button type="button" variant="ghost" size="xs" onClick={() => focusSelectedNode(200)} title={t("signal.focusSelectedTitle")}>
            <CrosshairIcon data-icon="inline-start" />
            {t("signal.focusSelected")}
          </Button>
          <Button type="button" variant="ghost" size="xs" onClick={() => fitOverview(260)} title={t("signal.fitAllTitle")}>
            {t("signal.fitAll")}
          </Button>
          {doc.topology.nodes.length > visibleNodeCount ? (
            <Button
              type="button"
              variant="ghost"
              size="xs"
              onClick={() => setShowAllNodes(true)}
              title={t("signal.showAllTitle")}
            >
              <LayersIcon data-icon="inline-start" />
              {t("signal.showAll")}
            </Button>
          ) : (
            <Button
              type="button"
              variant="ghost"
              size="xs"
              onClick={() => setShowAllNodes(false)}
              title={t("signal.mediaOnlyTitle")}
            >
              <CrosshairIcon data-icon="inline-start" />
              {t("signal.mediaOnly")}
            </Button>
          )}
          <Button type="button" variant="ghost" size="xs" onClick={handleResetLayout}>
            <LayoutGridIcon data-icon="inline-start" />
            {t("signal.resetLayout")}
          </Button>
        </div>
      </div>

      <div ref={containerRef} className="relative min-h-0 flex-1">
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          onNodesChange={onNodesChange}
          onNodeClick={(_, node) => {
            selectNode(node.id)
          }}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable={false}
          edgesFocusable={false}
          edgesReconnectable={false}
          deleteKeyCode={null}
          minZoom={0.2}
          maxZoom={1.8}
          zoomOnDoubleClick={false}
          panOnScroll
          selectionOnDrag={false}
          className="bg-transparent"
        >
          <Background
            variant={BackgroundVariant.Dots}
            gap={18}
            size={1}
            color="var(--border)"
          />
          <Panel position="bottom-right" className="!m-2 flex flex-col gap-1">
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  type="button"
                  variant="secondary"
                  size="icon-xs"
                  aria-label={t("signal.zoomInAria")}
                  onClick={() => void zoomIn({ duration: 140 })}
                >
                  <PlusIcon />
                </Button>
              </TooltipTrigger>
              <TooltipContent side="left">{t("signal.zoomIn")}</TooltipContent>
            </Tooltip>
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  type="button"
                  variant="secondary"
                  size="icon-xs"
                  aria-label={t("signal.zoomOutAria")}
                  onClick={() => void zoomOut({ duration: 140 })}
                >
                  <MinusIcon />
                </Button>
              </TooltipTrigger>
              <TooltipContent side="left">{t("signal.zoomOut")}</TooltipContent>
            </Tooltip>
            <Tooltip>
              <TooltipTrigger asChild>
                <Button
                  type="button"
                  variant="secondary"
                  size="icon-xs"
                  aria-label={t("signal.fitCanvasAria")}
                  onClick={() => void fitView({ padding: 0.12, duration: 220 })}
                >
                  <Maximize2Icon />
                </Button>
              </TooltipTrigger>
              <TooltipContent side="left">{t("signal.fitCanvas")}</TooltipContent>
            </Tooltip>
          </Panel>
        </ReactFlow>
      </div>
    </div>
  )
}

export function SignalFlow({ diffs }: { diffs: NodeDiff[] }) {
  return (
    <ReactFlowProvider>
      <SignalFlowCanvas diffs={diffs} />
    </ReactFlowProvider>
  )
}
