-- Synthetic silver.beneficiary_spine, so AI Analytics' beneficiary boards and chat can be shown on DEV
-- before a real loader exists. Invented values only: no Aadhaar, names, mobiles or addresses; 5,000
-- people, deterministic. Same data as egovernments/SDIP Phase-2/lenspack/sdip/chat-check/synthetic_spine.sql.
-- Run by setup.sh only when seedSyntheticSpine is true. Safe to repeat: the table is created if missing
-- and filled only while it is empty, so it never adds rows twice or writes into a table a loader filled.
CREATE TABLE IF NOT EXISTS silver.beneficiary_spine
(
  person_key String, district Nullable(String), district_source Nullable(String), block Nullable(String),
  block_source Nullable(String), tehsil_lgd_code Nullable(String), gender Nullable(String), gender_source Nullable(String), birth_year Nullable(UInt16),
  caste Nullable(String), caste_source Nullable(String), relation_to_hof Nullable(String), annual_income Nullable(Float64),
  in_pds Bool, in_mmsby Bool, in_anaaj_khareeb Bool, in_mmmdsy Bool, in_psp Bool, pds_active Nullable(UInt8),
  family_uid Nullable(String), family_source Nullable(String), is_family_head UInt8
) ENGINE = MergeTree ORDER BY person_key
COMMENT 'SYNTHETIC test data (sdip-clickhouse-setup seedSyntheticSpine): 5,000 invented people, not real beneficiaries';
INSERT INTO silver.beneficiary_spine
WITH number AS n, cityHash64(n, 'seed') AS h
SELECT
  concat('P', leftPad(toString(n), 6, '0')),
  if(h % 100 < 29, NULL, ['LUDHIANA', 'amritsar', 'Jalandhar ', 'PATIALA', 'Bathinda', 'Mohali'][1 + bitShiftRight(h, 8) % 6]),
  if(h % 100 < 29, NULL, ['pds', 'mmsby', 'mmmdsy'][1 + bitShiftRight(h, 12) % 3]),
  if(h % 7 = 0, NULL, concat('Block ', toString(1 + bitShiftRight(h, 16) % 12))),
  if(h % 7 = 0, NULL, ['mmmdsy', 'mmsby'][1 + bitShiftRight(h, 20) % 2]),
  toString(30000 + bitShiftRight(h, 24) % 40),
  -- Mixed like the real spine (coalesce of PDS code, then MMSBY / Anaaj / PSP text). The exact codes are an
  -- assumption for testing: PDS '1' male, '2' female, '3' other; text 'Male' / 'Female'.
  if((bitShiftRight(h, 1) % 10 < 6), ['1', '2', '1', '2', '3'][1 + bitShiftRight(h, 28) % 5], ['Male', 'Female'][1 + bitShiftRight(h, 29) % 2]),
  if((bitShiftRight(h, 1) % 10 < 6), 'pds', ['mmsby', 'anaaj_khareeb', 'psp'][1 + bitShiftRight(h, 30) % 3]),
  if(h % 50 = 0, NULL, toUInt16(1935 + bitShiftRight(h, 32) % 88)),
  if(h % 100 < 81, NULL, if(bitShiftRight(h, 36) % 2 = 0, toString(1 + bitShiftRight(h, 37) % 5), ['SC', 'ST', 'OTHER THAN SC/ST'][1 + bitShiftRight(h, 38) % 3])),
  if(h % 100 < 81, NULL, if(bitShiftRight(h, 36) % 2 = 0, 'pds', 'anaaj_khareeb')),
  ['SELF', 'WIFE', 'SON', 'DAUGHTER', '3'][1 + bitShiftRight(h, 40) % 5],
  if(bitShiftRight(h, 44) % 3 = 0, NULL, toFloat64((bitShiftRight(h, 46) % 40) * 10000)),
  bitShiftRight(h, 1) % 10 < 6, bitShiftRight(h, 2) % 10 < 5, bitShiftRight(h, 3) % 10 < 2, bitShiftRight(h, 4) % 10 < 3, bitShiftRight(h, 5) % 20 < 1,
  if(bitShiftRight(h, 1) % 10 < 6, toUInt8(bitShiftRight(h, 6) % 10 < 9), NULL),
  if(h % 100 < 24, NULL, concat('F', toString(intDiv(n, 4)))),
  if(h % 100 < 24, NULL, ['pds', 'mmsby'][1 + bitShiftRight(h, 7) % 2]),
  toUInt8(n % 4 = 0 AND h % 100 >= 24)
FROM numbers(5000)
WHERE (SELECT count() FROM silver.beneficiary_spine) = 0;
