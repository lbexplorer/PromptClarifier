import { useEffect, useRef, useState } from "react";

const modes = [
  {
    value: "auto",
    label: "自动判断",
    description: "自动选择合适的优化方式",
  },
  {
    value: "basic",
    label: "基础优化",
    description: "适合快速的日常优化，消除模糊表达，补充关键信息，让提示词更清晰明确",
  },
  {
    value: "professional",
    label: "专业改写",
    description: "将宽泛需求改写为专业、可执行、可验收的指令",
  },
  {
    value: "planning",
    label: "步骤规划",
    description: "把复杂需求拆成阶段、步骤、交付物与验收标准",
  },
];

/**
 * Optimization mode selector with explanatory menu options.
 *
 * @param {object} props - Component props.
 * @param {string} props.value - Currently selected mode value.
 * @param {(mode: string) => void} props.onChange - Callback invoked with the
 * selected mode value.
 * @returns {JSX.Element} Custom dropdown that displays mode titles and
 * descriptions.
 *
 * @remarks
 * A native select cannot render multi-line option descriptions consistently, so
 * this component uses a controlled button/listbox menu while preserving the
 * existing `mode` value contract with the backend.
 */
export default function ModeSelector({ value, onChange }) {
  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef(null);
  const selectedMode = modes.find((mode) => mode.value === value) ?? modes[0];

  useEffect(() => {
    /**
     * Close the menu when the user clicks outside the selector.
     *
     * @param {MouseEvent} event - Browser click event.
     * @returns {void}
     */
    function handleClickOutside(event) {
      if (!containerRef.current?.contains(event.target)) {
        setIsOpen(false);
      }
    }

    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  /**
   * Commit a selected mode and close the dropdown.
   *
   * @param {string} modeValue - Mode value sent later to /api/optimize.
   * @returns {void}
   */
  function handleSelect(modeValue) {
    onChange(modeValue);
    setIsOpen(false);
  }

  return (
    <div className="field mode-field" ref={containerRef}>
      <span id="mode-selector-label">优化提示词</span>
      <button
        type="button"
        className="mode-trigger"
        aria-haspopup="listbox"
        aria-expanded={isOpen}
        aria-label={`优化方式选择：${selectedMode.label}`}
        onClick={() => setIsOpen((open) => !open)}
      >
        <span className="mode-trigger-label">{selectedMode.label}</span>
        <span className="mode-trigger-icon" aria-hidden="true">
          ▾
        </span>
      </button>

      {isOpen && (
        <div className="mode-menu" role="listbox" aria-labelledby="mode-selector-label">
          {modes.map((mode) => {
            const isSelected = mode.value === selectedMode.value;

            return (
              <button
                key={mode.value}
                type="button"
                className={`mode-option${isSelected ? " is-selected" : ""}`}
                role="option"
                aria-selected={isSelected}
                onClick={() => handleSelect(mode.value)}
              >
                <span className="mode-option-copy">
                  <strong>{mode.label}</strong>
                  <small>{mode.description}</small>
                </span>
                {isSelected && (
                  <span className="mode-option-check" aria-hidden="true">
                    ✓
                  </span>
                )}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
