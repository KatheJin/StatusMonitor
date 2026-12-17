import {
  ArrowRight,
  ChevronRight,
  Headphones,
  Gamepad2,
  Globe,
  WifiOff,
  Moon,
  Shield,
  Radio,
  Laptop,
  Network,
  ScanLine,
  BookOpen,
  Waypoints,
} from "lucide-react";
import { languages, type Lang } from "./i18n";
import { desktopCopy } from "./desktopCopy";

const cases = [
  [
    Headphones,
    ["会议声音断续", "会議の音声が途切れる", "Choppy meeting audio"],
    [
      "记下断音时间，在历史报告里对照网关、两个公网目标和电脑负载。确认语音丢包还需要会议软件的音频统计。",
      "音が途切れた時刻でゲートウェイ・両参照先・端末負荷を照合します。音声の損失は会議アプリの統計で確認します。",
      "Mark when audio cut out. Compare gateway, references and PC load in history. Check the meeting app’s audio statistics to verify actual loss.",
    ],
    ["setup", "reports"],
  ],
  [
    Gamepad2,
    ["游戏突然卡顿", "ゲームが急に重くなる", "Sudden game lag"],
    [
      "对照卡顿时刻的延迟、未应答与电脑负载。回显不能判定游戏服务器故障，请同时查看游戏内网络统计。",
      "遅延・無応答・端末負荷を同時刻で比較します。サーバー障害は断定できないため、ゲーム内の通信統計も確認してください。",
      "Compare delay, missed replies and PC load at that moment. Echoes cannot identify a game server fault. Check in-game statistics too.",
    ],
    ["setup", "reports"],
  ],
  [
    Globe,
    ["某个网站打不开", "特定のサイトが開かない", "One website won’t load"],
    [
      "填写 HTTPS 地址，授权后分开看域名解析、连接和 HTTP 响应。单次结果只代表当前路径，可对照另一网站。",
      "HTTPS アドレスを指定し、許可後に名前解決・接続・HTTP 応答を順に確認します。今回の経路だけの結果なので別サイトとも比較してください。",
      "Enter an HTTPS address. After approval, check DNS, connection and HTTP response separately. One result covers only this path. Compare a second site.",
    ],
    ["website"],
  ],
  [
    WifiOff,
    [
      "连上 Wi-Fi 却无法上网",
      "Wi-Fi 接続中に通信できない",
      "Wi-Fi without internet",
    ],
    [
      "先检查网关，再单独允许公网检测。对照 DNS 和 HTTPS 阶段。网关可能不应答回显，单凭超时不能判定断网。",
      "まずゲートウェイを確認し、別途許可して外部の DNS と HTTPS を比較します。ゲートウェイの無応答だけで切断は断定できません。",
      "Check the gateway first. Separately authorize an internet check and compare DNS with HTTPS. A silent gateway alone cannot establish an outage.",
    ],
    ["gateway", "internet-once"],
  ],
  [
    Moon,
    ["晚上经常变慢", "夜に遅くなる", "Slower in the evening"],
    [
      "比较同一网络、目标和配置下最近一周 19–20 时与其余时段。两组样本不足时继续记录，不能据此判断运营商责任。",
      "同一回線・宛先・設定で直近7日の19〜20時と他の時間帯を比較します。両方に十分な記録が必要で、事業者の責任は断定できません。",
      "Compare 19:00–20:00 with other hours over seven days using the same network, targets and settings. Collect more observations if either group is sparse. ISP responsibility remains unknown.",
    ],
    ["evening", "setup"],
  ],
  [
    Shield,
    [
      "代理或 VPN 无法访问",
      "プロキシ・VPN で接続できない",
      "Proxy or VPN issues",
    ],
    [
      "选择对应路径，核实适配器或本地代理端口，再授权检测。不会更改系统配置，结果不能代表所有应用的分流。",
      "対象の経路を選び、アダプターまたはローカルポートを確認してから許可します。設定は変えず、他のアプリの経路は保証しません。",
      "Select a path, check the adapter or local proxy port, then authorize. System settings stay unchanged. Other apps may use different routes.",
    ],
    ["proxy", "vpn-once"],
  ],
] as const;
export type Action =
  | (typeof cases)[number][3][number]
  | "lab"
  | "monitoring"
  | "analysis"
  | "references"
  | "host";
type Props = {
  lang: Lang;
  choice: number;
  pick: (i: number) => void;
  act: (a: Action) => void;
  short?: boolean;
};

export function Symptoms({ lang, choice, pick, act, short }: Props) {
  const ix = languages.indexOf(lang);
  const [, heading, body, actions] = cases[choice];
  return (
    <section className={short ? "shortcuts" : "problems"}>
      {short && (
        <div className="section-title">
          <h2>
            {["遇到了什么问题？", "どんな問題ですか？", "What happened?"][ix]}
          </h2>
          <button className="link" onClick={() => pick(0)}>
            {["全部排查", "すべて見る", "All symptoms"][ix]}{" "}
            <ChevronRight size={14} />
          </button>
        </div>
      )}
      <div className="choices">
        {cases.slice(0, short ? 3 : cases.length).map(([Icon, title], i) => (
          <button
            key={i}
            onClick={() => pick(i)}
            aria-pressed={short ? undefined : choice === i}
          >
            <Icon size={19} />
            {title[ix]}
            <ChevronRight size={15} />
          </button>
        ))}
      </div>
      {!short && (
        <div className="answer" aria-live="polite">
          <h2>{heading[ix]}</h2>
          <p>{body[ix]}</p>
          <div className="actions">
            {actions.map((a, i) => (
              <button
                key={a}
                className={i === 0 ? "primary" : ""}
                onClick={() => act(a)}
              >
                {
                  desktopCopy[
                    a === "setup"
                      ? "configure"
                      : a === "reports"
                        ? "locate"
                        : a === "evening"
                          ? "compareEvening"
                          : "choice_" + a
                  ][ix]
                }
                <ArrowRight size={15} />
              </button>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}

const tools = [
  ["lab", "choose", ScanLine],
  ["monitoring", "legacyTools", Radio],
  ["host", "resources", Laptop],
  ["vpn-once", "choice_vpn-once", Network],
  ["proxy", "choice_proxy", Shield],
  ["references", "references", Waypoints],
  ["analysis", "analysis", BookOpen],
] as const;
export function Toolbox({ lang, act }: { lang: Lang; act: Props["act"] }) {
  return (
    <div className="choices">
      {tools.map(([a, k, Icon]) => (
        <button key={a} onClick={() => act(a)}>
          <Icon size={18} />
          {desktopCopy[k][languages.indexOf(lang)]}
          <ChevronRight size={14} />
        </button>
      ))}
    </div>
  );
}
