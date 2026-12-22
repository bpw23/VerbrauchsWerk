import { Droplets, Flame, Thermometer, Wind, Zap } from "lucide-react";

export const meterKinds = [
  { value: "strom", label: "Strom", icon: Zap },
  { value: "wasser", label: "Wasser", icon: Droplets },
  { value: "gas", label: "Gas", icon: Flame },
  { value: "heizung", label: "Heizung", icon: Thermometer },
  { value: "luft", label: "Luft", icon: Wind },
];

export function MeterKindIcon({ kind, size = 21, className = "" }) {
  const Icon = meterKinds.find((item) => item.value === kind)?.icon || Zap;
  return <Icon size={size} className={className} aria-hidden="true" />;
}
