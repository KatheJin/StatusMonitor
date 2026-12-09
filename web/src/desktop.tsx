import { useState } from "react";
import { createRoot } from "react-dom/client";
import { Activity } from "lucide-react";
import { NetworkDiagnostics } from "./NetworkDiagnostics";
import { languages, type Lang } from "./i18n";
import "./style.css";
import "./desktop.css";

const titles = ["网络诊断", "ネットワーク診断", "Network diagnostics"];
const introduction = [
  "从本机演示开始。点击开始检测后才会测量；打开历史不会重新检测。",
  "まず端末内のテストを試してください。測定は開始ボタンを押したときだけ実行され、履歴はいつでも読めます。",
  "Start with the loopback test on this computer. Measurements begin when you press Start test. You can open history at any time.",
];

function Desktop() {
  const [lang, language] = useState<Lang>(() => navigator.language.startsWith("zh") ? "zh-CN" :
    navigator.language.startsWith("ja") ? "ja-JP" : "en-US");
  const index = languages.indexOf(lang);
  document.documentElement.lang = lang;
  return <main className="desktop-shell">
    <header><div className="desktop-brand"><Activity size={22}/> Status Monitor</div>
      <label className="lang"><select aria-label="Language" value={lang} onChange={e => language(e.target.value as Lang)}>
        {languages.map((v,i) => <option key={v} value={v}>{["简体中文","日本語","English"][i]}</option>)}
      </select></label></header>
    <h1>{titles[index]}</h1><p className="desktop-intro">{introduction[index]}</p>
    <NetworkDiagnostics lang={lang} tick={0} desktop/>
  </main>;
}
createRoot(document.getElementById("root")!).render(<Desktop/>);
