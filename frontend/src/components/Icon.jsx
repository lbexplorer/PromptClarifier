import {
  Check,
  ChevronDown,
  Cpu,
  FileText,
  Play,
  Settings2,
  SlidersHorizontal,
  Sparkles,
  TerminalSquare,
} from "lucide-react";

const iconMap = {
  check: Check,
  chevronDown: ChevronDown,
  cpu: Cpu,
  fileText: FileText,
  play: Play,
  settings: Settings2,
  sliders: SlidersHorizontal,
  sparkles: Sparkles,
  terminal: TerminalSquare,
};

export default function Icon({ name, size = 16, strokeWidth = 2, ...props }) {
  const LucideIcon = iconMap[name];

  if (!LucideIcon) {
    return null;
  }

  return <LucideIcon aria-hidden="true" focusable="false" size={size} strokeWidth={strokeWidth} {...props} />;
}
