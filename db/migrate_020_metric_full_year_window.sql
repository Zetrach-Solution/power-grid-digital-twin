-- migrate_020: APE, r and CV-RMSE are defined over the full fiscal year (IWA-82, decision 0004)
--
-- Why. Decision 0004 (docs/decisions/0004-scoring-protocol.md, point 1) retired
-- the 168-hour representative week as a scoring window: station-level metrics are
-- computed over the full fiscal year, with the validator's fault mask applied to
-- the truth. The scorer already works that way (dt/validate/station_scores.py,
-- and gen_val_daily_fy2024.py before it). canonical.metric_catalog still says
-- "the 168 hours of the week", and the map and the API quote the catalogue, so
-- the published definition and the computed number disagreed.
--
-- What changes: definition_ja and definition_en of metric.ape, metric.cv and
-- metric.r, and nothing else. Keys, names, caveats and sort order are untouched.
-- The wording uses the terms in docs/GLOSSARY.md ("full-year window / scored
-- hours" and "fault mask", added with this migration). The Japanese APE definition
-- also changes 予測 (forecast) to 推計 (estimate), as the glossary requires.  cjk-ok: source-term
--
-- Not changed, deliberately:
--   - the peak metrics (pk, spk, wpk) have no rows in the catalogue, so there is
--     nothing to reword;
--   - metric.ape's caveat still says it is computed after bank caliber proration
--     (bk). Whether the scorer applies bk is a question for the validator, asked
--     on IWA-82 rather than assumed here.
--
-- Safety: the update must touch exactly three rows, or the migration raises and
-- nothing changes. An UPDATE that silently matches nothing is a migration that
-- reports success and does nothing.
--
-- Reversal, restoring the previous text verbatim:
--   UPDATE canonical.metric_catalog SET
--     definition_ja = '|予測平均−真値平均| ÷ |真値平均|(代表週・水準誤差)',  cjk-ok: data
--     definition_en = 'Absolute difference between the estimated mean and the truth mean, divided by the truth mean (representative week, level error).'
--     WHERE key = 'metric.ape';
--   UPDATE canonical.metric_catalog SET
--     definition_ja = 'RMSE(週168h) ÷ |真値平均|',  cjk-ok: data
--     definition_en = 'RMSE over the 168 hours of the week, divided by the truth mean.'
--     WHERE key = 'metric.cv';
--   UPDATE canonical.metric_catalog SET
--     definition_ja = '週168hのPearson相関(形状のみ・水準無関係)',  cjk-ok: data
--     definition_en = 'Pearson correlation over the 168 hours of the week: shape only, independent of level.'
--     WHERE key = 'metric.r';

DO $$
DECLARE n integer;
BEGIN
  UPDATE canonical.metric_catalog AS m
     SET definition_ja = v.dja, definition_en = v.den
    FROM (VALUES
      ('metric.ape',
       '|推計平均−真値平均| ÷ 真値平均。年度通年の評価時間(異常値マスク後の真値と推計がともにある毎時)で計算する水準誤差', -- cjk-ok: data
       'Absolute difference between the estimated mean and the truth mean, divided by the truth mean, over the scored hours of the fiscal year: every hour in which the estimate and the truth, with the fault mask applied, are both present. A level error.'),
      ('metric.cv',
       '評価時間のRMSE ÷ 同じ評価時間の真値平均。年度通年、真値は異常値マスク後', -- cjk-ok: data
       'RMSE over the scored hours of the fiscal year, divided by the truth mean over the same hours, with the fault mask applied to the truth.'),
      ('metric.r',
       '年度通年の評価時間でのPearson相関(形状のみ・水準に依存しない)。真値は異常値マスク後', -- cjk-ok: data
       'Pearson correlation over the scored hours of the fiscal year, with the fault mask applied to the truth: shape only, independent of level.')
    ) AS v(key, dja, den)
   WHERE m.key = v.key;
  GET DIAGNOSTICS n = ROW_COUNT;
  IF n <> 3 THEN
    RAISE EXCEPTION 'migrate_020: expected to update 3 metric definitions, updated %', n;
  END IF;
END $$;
