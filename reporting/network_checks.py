"""Reviewed, read-only differential checks. Branches describe future observations only."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Check:
    signals: tuple[str, str]
    # Each localized paragraph identifies a measurement and two distinguishable results.
    zh: str
    ja: str
    en: str

    def text(self):
        return {"zh-CN": self.zh, "ja-JP": self.ja, "en-US": self.en}


CHECKS = {
    "upstream_wait": Check(("upstream_deadline", "origin_status"),
        "核对网关等待期限和同一请求的源服务完成时间。到期后源服务才完成支持等待期限假设；源服务及时返回相同错误则优先查源服务。",
        "ゲートウェイの期限と配信元の完了時刻を照合します。期限後の完了なら待ち時間を、期限内に同じエラーが出た場合は配信元を調べます。",
        "Match the gateway deadline to origin completion. Late completion supports a deadline hypothesis; an on-time matching error warrants origin inspection."),
    "process_cpu": Check(("one_process_busy", "host_wide_activity"),
        "在已有的同机进程与整机 CPU 样本中比较相同时段。单个进程占主导时查该进程；广泛负载时核查整机调度。缺少进程数据时无法判别。",
        "端末とプロセス別の CPU 記録を同時刻で比較します。一つに集中すればそのプロセスを、広く分散すれば端末全体の負荷を確認します。記録がなければ判断を保留します。",
        "Compare existing observer process and host CPU samples. A dominant process warrants inspecting that workload; distributed load warrants checking host scheduling. Without process samples the distinction is unresolved."),
    "paging_trend": Check(("paging_increases", "low_memory_only"),
        "对照本机可用内存与同期分页记录。分页持续上升时查内存压力；只有单次低内存样本时先核实趋势。",
        "空きメモリと同時刻のページングを照合します。増加が続くならメモリ負荷を、単発の低値だけなら推移を確認します。",
        "Compare observer available memory with paging over time. Rising paging warrants memory-pressure investigation; a lone low reading needs a trend."),
    "disk_operations": Check(("latency_with_io", "idle_or_unmeasured"),
        "将磁盘延迟与该设备同一时段的操作数对齐。有实际 I/O 时再检查排队；设备空闲或操作数未知时不能确认竞争。",
        "ディスク遅延と同じ装置の操作数を照合します。I/O があれば待ち行列を調べ、アイドルまたは操作数不明なら競合を保留します。",
        "Align device latency with completed operations. Inspect queueing if there was activity; an idle device or missing operation count cannot establish contention."),
    "resolver_scope": Check(("one_name_fails", "several_names_fail"),
        "核对同一路径、同一解析器的已有解析记录。仅一个名称失败时先核查该名称；多个名称同时失败时再核查解析器及其可达性。",
        "同じ経路・リゾルバーの記録を照合します。一つの名前だけ失敗するなら名前側を、複数が同時に失敗するならリゾルバーと到達経路を調べます。",
        "Compare saved lookups on the same resolver and path. A single failing name points the next check toward that name; several failures warrant checking resolver reachability."),
    "connect_scope": Check(("target_only", "shared_path"),
        "比较同一时间、同一路径的连接记录。仅目标失败时核查目标监听状态；对照也失败时核查共同路径。",
        "同時刻・同経路の接続記録を比べます。対象だけが失敗した場合は待受状態を、対照も失敗した場合は共通経路を確認します。",
        "Compare contemporaneous connection records on the same path. Inspect the listener if only the target fails, or the shared path if the control also fails."),
    "handshake_stage": Check(("handshake_only", "before_handshake"),
        "对齐 TCP 建连和 TLS 握手记录。TCP 成功而握手失败时核查证书与对端；尚未建连时先核查连接路径。",
        "TCP 接続と TLS ハンドシェイクの記録を照合します。TCP 成功後の失敗なら証明書と接続先、接続前なら経路を確認します。",
        "Align TCP and TLS records. Inspect peer identity and trust after a successful connect with a failed handshake; investigate the path if no connection formed."),
    "responder_scope": Check(("origin_matches", "intermediary_only"),
        "用同一请求的记录核对源服务与中间层状态码。源服务也返回该错误时查应用；仅中间层记录错误时查转发链路。",
        "同じ要求について配信元と中継点のステータスを照合します。配信元にも同じエラーがあればアプリを、中継点だけなら転送経路を調べます。",
        "Match the request at the origin and intermediary. A matching origin error warrants application inspection; an intermediary-only error warrants checking forwarding."),
    "response_phases": Check(("wait_after_connect", "connection_slower"),
        "用同方法、同路径历史分解连接与首字节等待。仅等待增加时核对上游处理；连接阶段也增加时检查传输路径。",
        "同じ方法・経路の過去の測定と接続時間・最初のバイトまでの待ちを比べます。待ちだけなら上流処理、接続も遅ければ経路を調べます。",
        "Compare connect and first-byte waits with like-for-like history. Longer waits after connection warrant upstream timing; slower connects warrant a path check."),
    "deadline_stage": Check(("before_connection", "after_connection"),
        "对齐已有客户端期限与阶段时间。建连前耗尽期限时核查路径；建连后耗尽时核查响应等待。缺少阶段记录则保留两种解释。",
        "クライアントの期限と通信段階を照合します。接続前の期限切れなら経路、接続後なら応答待ちを調べます。記録がなければ両方を保留します。",
        "Align the deadline with phase timestamps. Expiry before connection warrants a path check; expiry after connection warrants inspecting response wait. Leave both open without timings."),
    "pressure_scope": Check(("aligned_pressure", "pressure_without_slowdown"),
        "比较本机资源读数和同一时段的请求耗时，再看健康时段。两者一起升高时细查本机竞争；压力高而请求正常时保留资源与故障无关的解释。",
        "端末の資源と要求時間を同時刻と正常時で比較します。両方が増えれば端末の競合を調べ、高負荷でも要求が正常なら独立した負荷の可能性を残します。",
        "Compare observer resource readings and request times in affected and healthy intervals. Aligned increases warrant local investigation; healthy transfers under load argue for incidental pressure."),
    "route_binding": Check(("bound_route_matches", "path_unverified"),
        "核对目的路由、预期接口和实际绑定来源。三者匹配才解释该路径的记录；未匹配或缺少记录时保持该路径可达性未知。",
        "宛先経路、想定インターフェイス、実際の送信元を照合します。一致した記録だけをその経路に帰属し、不一致や欠測なら到達性を保留します。",
        "Match destination route, expected interface and actual source binding. Attribute a sample to that path only if they agree; otherwise leave reachability unknown."),
    "proxy_stage": Check(("local_proxy_unreachable", "proxy_reached_upstream_failed"),
        "核对代理对端连接、协商及上游结果。未连接本地代理时查代理入口；代理已接受而上游失败时查代理侧解析或转发。",
        "プロキシ接続・交渉・上流結果を照合します。ローカル接続前なら入口を、受理後の失敗ならプロキシ側の名前解決や転送を確認します。",
        "Compare the proxy peer, negotiation and upstream result. A failed local connection warrants checking the listener; acceptance followed by failure warrants checking proxy-side resolution or forwarding."),
    "gateway_control": Check(("echo_only", "lan_and_path_fail"),
        "对照同一时段网关 Echo 与该接口上的已授权连接记录。仅 Echo 缺失可与 ICMP 过滤相容；两者均失败时再查本地链路。",
        "同時刻のゲートウェイ Echo と同じインターフェイスの接続記録を比べます。Echo だけ欠けるなら ICMP フィルタも考え、両方失敗なら LAN を調べます。",
        "Compare gateway echo with existing transfers on its interface. Missing echo alone is consistent with ICMP filtering; failures in both justify inspecting the local link."),
    "link_scope": Check(("active_link_errors", "unrelated_interface"),
        "按目的路由核对物理接口与同期错误计数。活动接口上错误增加时查本地链路；只在其他接口出现时保留独立现象。",
        "宛先経路と物理インターフェイス別のエラー差分を照合します。使用中の回線だけで増加すれば回線を、別の回線だけなら独立した事象として扱います。",
        "Match the destination route to interface error deltas. Inspect link quality for errors on the active interface; retain errors on another interface as a separate observation."),
    "phase_trace": Check(("phase_matches", "phase_disagrees"),
        "将同一事务的客户端阶段记录与相同路径对照对齐。相同阶段失败时查共同依赖；记录不一致时先核对事务与观测点。",
        "同一通信の段階記録と同じ経路の対照を照合します。同じ段階の失敗は共通依存先を、不一致は通信の識別と観測位置を先に確認します。",
        "Align the client's phase trace with a matched control. Failure in the same phase warrants checking a shared dependency; disagreement warrants verifying transaction and observer identity first."),
}
