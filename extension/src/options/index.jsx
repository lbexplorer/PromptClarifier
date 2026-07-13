import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";

import { MESSAGE_TYPES } from "../shared/constants.js";
import {
  getPermissionPattern,
  isLocalApiBaseUrl,
  isManagedLocalApiBaseUrl,
  loadSettings,
  normalizeApiBaseUrl,
  saveSettings,
} from "../shared/settings.js";
import "./options.css";


function OptionsApp() {
  const [enabled, setEnabled] = useState(true);
  const [apiBaseUrl, setApiBaseUrl] = useState("http://127.0.0.1:8000");
  const [savedApiBaseUrl, setSavedApiBaseUrl] = useState("http://127.0.0.1:8000");
  const [status, setStatus] = useState({ type: "", message: "" });
  const [isBusy, setIsBusy] = useState(false);

  useEffect(() => {
    loadSettings()
      .then((settings) => {
        setEnabled(settings.enabled);
        setApiBaseUrl(settings.apiBaseUrl);
        setSavedApiBaseUrl(settings.apiBaseUrl);
      })
      .catch(() => setStatus({ type: "error", message: "读取扩展设置失败。" }));
  }, []);

  async function handleSave(event) {
    event.preventDefault();
    setIsBusy(true);
    setStatus({ type: "", message: "" });

    try {
      const normalizedUrl = normalizeApiBaseUrl(apiBaseUrl);
      if (!isLocalApiBaseUrl(normalizedUrl)) {
        const granted = await chrome.permissions.request({ origins: [getPermissionPattern(normalizedUrl)] });
        if (!granted) {
          throw new Error("未获得该 HTTPS 后端的访问权限。");
        }
      }

      const previousPattern = isLocalApiBaseUrl(savedApiBaseUrl) ? null : getPermissionPattern(savedApiBaseUrl);
      const nextSettings = await saveSettings({ enabled, apiBaseUrl: normalizedUrl });
      if (previousPattern && previousPattern !== getPermissionPattern(nextSettings.apiBaseUrl)) {
        await chrome.permissions.remove({ origins: [previousPattern] });
      }

      setApiBaseUrl(nextSettings.apiBaseUrl);
      setSavedApiBaseUrl(nextSettings.apiBaseUrl);
      setStatus({ type: "success", message: "设置已保存。" });
    } catch (error) {
      setStatus({ type: "error", message: error.message || "保存设置失败。" });
    } finally {
      setIsBusy(false);
    }
  }

  async function handleCheckBackend() {
    setIsBusy(true);
    setStatus({ type: "", message: "" });
    try {
      const response = await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.CHECK_BACKEND });
      if (!response?.ok) {
        throw new Error(response?.error?.message || "后端检查失败。" );
      }
      setStatus({ type: "success", message: `连接成功：${response.data.apiBaseUrl}` });
    } catch (error) {
      setStatus({ type: "error", message: error.message || "无法连接后端。" });
    } finally {
      setIsBusy(false);
    }
  }

  async function handleStopBackend() {
    setIsBusy(true);
    setStatus({ type: "", message: "" });
    try {
      const response = await chrome.runtime.sendMessage({ type: MESSAGE_TYPES.STOP_BACKEND });
      if (!response?.ok) {
        throw new Error(response?.error?.message || "停止本地后端失败。");
      }
      setStatus({
        type: "success",
        message: response.data?.message || "本地后端停止操作已完成。",
      });
    } catch (error) {
      setStatus({ type: "error", message: error.message || "停止本地后端失败。" });
    } finally {
      setIsBusy(false);
    }
  }

  return (
    <main className="options-shell">
      <header className="options-header">
        <span className="brand-mark" aria-hidden="true">✦</span>
        <div>
          <p className="eyebrow">PromptClarifier</p>
          <h1>浏览器扩展设置</h1>
          <p>配置 ChatGPT 输入框中的快速提示词优化功能。</p>
        </div>
      </header>

      <form className="settings-card" onSubmit={handleSave}>
        <label className="toggle-row">
          <span>
            <strong>启用扩展</strong>
            <small>关闭后将不在 ChatGPT 页面注入优化按钮。</small>
          </span>
          <input type="checkbox" checked={enabled} onChange={(event) => setEnabled(event.target.checked)} />
        </label>

        <label className="field-group">
          <span>后端地址</span>
          <input
            type="url"
            value={apiBaseUrl}
            onChange={(event) => setApiBaseUrl(event.target.value)}
            placeholder="http://127.0.0.1:8000"
            spellCheck="false"
          />
          <small>本地地址可使用 HTTP；远程地址必须使用 HTTPS 并授权访问。</small>
        </label>

        <div className="action-row">
          <button className="primary-button" type="submit" disabled={isBusy}>保存设置</button>
          <button className="secondary-button" type="button" onClick={handleCheckBackend} disabled={isBusy}>
            检查后端连接
          </button>
          <button
            className="danger-button"
            type="button"
            onClick={handleStopBackend}
            disabled={isBusy || !isManagedLocalApiBaseUrl(savedApiBaseUrl)}
          >
            停止本地后端
          </button>
        </div>

        <p className="managed-note">
          自动启动的本地后端连续空闲 20 分钟后会自动退出；停止按钮只管理扩展自动启动的实例。
        </p>

        {status.message && <p className={`status-message ${status.type}`} role="status">{status.message}</p>}
      </form>

      <aside className="privacy-note">
        <strong>隐私边界</strong>
        <p>扩展只读取当前 ChatGPT 输入框内容，不读取聊天历史，也不会保存提示词或模型密钥。</p>
      </aside>
    </main>
  );
}

createRoot(document.getElementById("root")).render(<OptionsApp />);
