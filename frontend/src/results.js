// Read from the raw benchmark files when the page is built, never typed here.
import { replies, summary } from "../../benchmarks/results/1_speed.json";
import {
  acknowledged_but_not_decided, acknowledged_but_not_stored, kills,
} from "../../benchmarks/results/3_crash.json";
import { correct, total } from "../../benchmarks/results/4_rules_qwen3-8b.json";
import { number } from "./format.js";

export const RESULTS = [
  `${number(replies)} replies decided in ${summary.process_median_seconds_2_workers.toFixed(1)} s with 2 workers`,
  `${acknowledged_but_not_stored + acknowledged_but_not_decided} acknowledged messages lost across ${kills.api + kills.worker} kill\u00a0-9s`,
  `${correct} of ${total} English rules converted correctly`,
];
export const CODE_LINK = "https://github.com/Goyamjain06/orderrelay";
export const RESULTS_LINK = `${CODE_LINK}#measured-results`;
