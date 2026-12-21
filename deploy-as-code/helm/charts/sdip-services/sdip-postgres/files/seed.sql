-- Synthetic SDIP registry data for Postgres (database sswcd) (egovernments/SDIP Phase-2/services/registry-demo/data,
-- generate_synthetic.py): every value is invented; no real person, Aadhaar, PAN or account appears.
-- Generated; do not edit by hand. Safe to repeat: tables are created if missing and filled only while empty.

\set ON_ERROR_STOP on
BEGIN;
CREATE SCHEMA IF NOT EXISTS raw;
CREATE TABLE IF NOT EXISTS raw.mmmdsy_full_enriched (
  "beneficiary_id" text,
  "beneficiary_name" text,
  "dob" text,
  "ref_code" text,
  "block_name" text,
  "location_code" text,
  "district" text,
  "address" text,
  "mobile" text,
  "vault_key" text,
  "aadhar_decrypt" text,
  "has_valid_aadhaar" text
);
DO $seed$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM raw.mmmdsy_full_enriched) THEN
INSERT INTO raw.mmmdsy_full_enriched VALUES
('MMMDSY-SYN-000001', 'Rupinder Devi', '11-09-1989', 'REF4762863', 'Jagraon', '87844', 'Ludhiana', 'VPO Sidhwan Khurd, Block Jagraon, Distt Ludhiana', '9999000001', 'vk_50a688ac461576019dba4f9f', 'XXXXXXXX7951', '1'),
('MMMDSY-SYN-000002', 'Ravinder Sandhu', '03-06-1989', 'REF7726566', 'Khanna', '98100', 'Ludhiana', 'VPO Rampur Kalan, Block Khanna, Distt Ludhiana', '9999000002', 'vk_e5401a2cf2774da1dc97bfaf', 'XXXXXXXX5184', '1'),
('MMMDSY-SYN-000003', 'Rajinder Gill', '11-04-1972', 'REF5648261', 'Nakodar', '48989', 'Jalandhar', 'VPO Shankar Pind, Block Nakodar, Distt Jalandhar', '9999000003', 'vk_5f43746bdd0e0ce8fba678fc', 'XXXXXXXX9449', '1'),
('MMMDSY-SYN-000004', 'Pooja Rani', '12-06-1966', 'REF3929785', 'Rampura', '81531', 'Bathinda', 'VPO Mehraj Kalan, Block Rampura, Distt Bathinda', '9999000004', 'vk_b1c7a429007382f70aef0925', 'XXXXXXXX8672', '1'),
('MMMDSY-SYN-000005', 'Seema Rani', '06-07-1981', 'REF9143989', 'Rampura', '31600', 'Bathinda', 'VPO Mehraj Kalan, Block Rampura, Distt Bathinda', '9999000005', 'vk_ba0b0172121c934d606aeeb7', 'XXXXXXXX6339', '1'),
('MMMDSY-SYN-000006', 'Kamaljit Sandhu', '28-03-1980', 'REF5496603', 'Nabha', '61578', 'Patiala', 'VPO Dhingi Majra, Block Nabha, Distt Patiala', '9999000006', 'vk_a7f94802b2361cbd33e6c9f1', 'XXXXXXXX9416', '1'),
('MMMDSY-SYN-000007', 'Kamaljit Sharma', '01-07-1991', 'REF2135182', 'Rampura', '40086', 'Bathinda', 'VPO Mehraj Kalan, Block Rampura, Distt Bathinda', '9999000007', 'vk_036e9c5f03ccbbb6b62d0f23', 'XXXXXXXX2104', '1'),
('MMMDSY-SYN-000008', 'Sunita Devi', '11-08-1977', 'REF6353538', 'Sunam', '53579', 'Sangrur', 'VPO Ubhawal, Block Sunam, Distt Sangrur', '9999000008', 'vk_723cdecbd1927522dab245e7', 'XXXXXXXX5766', '1'),
('MMMDSY-SYN-000009', 'Baljit Kaur', '28-01-1972', 'REF7025575', 'Jagraon', '89639', 'Ludhiana', 'VPO Sidhwan Khurd, Block Jagraon, Distt Ludhiana', '9999000009', 'vk_7500ebc2e86455e9abfb5c50', 'XXXXXXXX1635', '1'),
('MMMDSY-SYN-000010', 'Ravinder Kaur', '07-05-1952', 'REF3805817', 'Sunam', '35661', 'Sangrur', 'VPO Ubhawal, Block Sunam, Distt Sangrur', '9999000010', 'vk_99727e3977abaf7d5de5423f', 'XXXXXXXX8020', '1'),
('MMMDSY-SYN-000011', 'Neelam Sandhu', '01-06-1978', 'REF9454087', 'Jagraon', '13338', 'Ludhiana', 'VPO Sidhwan Khurd, Block Jagraon, Distt Ludhiana', '9999000011', 'vk_58de9920c4e7feea12210043', 'XXXXXXXX9250', '1'),
('MMMDSY-SYN-000012', 'Inderjit Devi', '21-03-1999', 'REF2533488', 'Jagraon', '11574', 'Ludhiana', 'VPO Sidhwan Khurd, Block Jagraon, Distt Ludhiana', '9999000012', 'vk_2aa654fc4d6906f63c659838', 'XXXXXXXX1345', '1'),
('MMMDSY-SYN-000013', 'Balwinder Gill', '04-12-1963', 'REF4143127', 'Khanna', '86081', 'Ludhiana', 'VPO Rampur Kalan, Block Khanna, Distt Ludhiana', '9999000013', 'vk_c6a5e74680f15f3f8462ff46', 'XXXXXXXX6620', '1'),
('MMMDSY-SYN-000014', 'Jasvir Gill', '01-02-1961', 'REF8790579', 'Jagraon', '94100', 'Ludhiana', 'VPO Sidhwan Khurd, Block Jagraon, Distt Ludhiana', '9999000014', 'vk_477fafe25ddb9f4efe2b5dde', 'XXXXXXXX5599', '1'),
('MMMDSY-SYN-000015', 'Meena Gill', '15-02-2003', 'REF2516603', 'Rajpura', '85905', 'Patiala', 'VPO Bhedwal, Block Rajpura, Distt Patiala', '9999000015', 'vk_3260a5e31d71e7b12e1206c5', 'XXXXXXXX7337', '1'),
('MMMDSY-SYN-000016', 'Pooja Kaur', '30-08-1960', 'REF3654570', 'Sunam', '70802', 'Sangrur', 'VPO Ubhawal, Block Sunam, Distt Sangrur', '9999000016', 'vk_dca6ef3ae2f09129b81750ee', 'XXXXXXXX9304', '1'),
('MMMDSY-SYN-000017', 'Inderjit Kaur', '30-03-1979', 'REF7415256', 'Nabha', '43644', 'Patiala', 'VPO Dhingi Majra, Block Nabha, Distt Patiala', '9999000017', 'vk_d1d652519107461ec2380a90', 'XXXXXXXX9922', '1'),
('MMMDSY-SYN-000018', 'Amarjit Kaur', '02-03-1963', 'REF4654065', 'Ajnala', '49287', 'Amritsar', 'VPO Chamiari, Block Ajnala, Distt Amritsar', '9999000018', 'vk_3468f2c6595a4339cfa2c190', 'XXXXXXXX4707', '1'),
('MMMDSY-SYN-000019', 'Rajinder Sharma', '14-04-1964', 'REF1319089', 'Ajnala', '62423', 'Amritsar', 'VPO Chamiari, Block Ajnala, Distt Amritsar', '9999000019', 'vk_c46e798c27d46738a1259212', 'XXXXXXXX2249', '1'),
('MMMDSY-SYN-000020', 'Hardeep Sandhu', '30-01-1970', 'REF3837500', 'Rajpura', '22164', 'Patiala', 'VPO Bhedwal, Block Rajpura, Distt Patiala', '9999000020', 'vk_ef3560c336226ca81c39f5d9', 'XXXXXXXX0555', '1'),
('MMMDSY-SYN-000021', 'Kamaljit Sandhu', '20-06-1985', 'REF8710130', 'Rajpura', '68171', 'Patiala', 'VPO Bhedwal, Block Rajpura, Distt Patiala', '9999000021', 'vk_33e5383e5914784395f36440', 'XXXXXXXX6659', '1'),
('MMMDSY-SYN-000022', 'Charanjit Sharma', '30-01-1989', 'REF6744522', 'Rajpura', '75804', 'Patiala', 'VPO Bhedwal, Block Rajpura, Distt Patiala', '9999000022', 'vk_a2161cf071af81186180b154', 'XXXXXXXX2928', '1'),
('MMMDSY-SYN-000023', 'Rupinder Sandhu', '02-01-1976', 'REF6255621', 'Khanna', '96980', 'Ludhiana', 'VPO Rampur Kalan, Block Khanna, Distt Ludhiana', '9999000023', 'vk_2a8cf69a3dc433688c8e1bb0', 'XXXXXXXX2512', '1'),
('MMMDSY-SYN-000024', 'Jasvir Gill', '17-03-1987', 'REF1586902', 'Ajnala', '51008', 'Amritsar', 'VPO Chamiari, Block Ajnala, Distt Amritsar', '9999000024', 'vk_eef078db7b0bdfdd3beeb1f0', 'XXXXXXXX1560', '1'),
('MMMDSY-SYN-000025', 'Ravinder Sandhu', '13-01-1973', 'REF1452033', 'Sunam', '21159', 'Sangrur', 'VPO Ubhawal, Block Sunam, Distt Sangrur', '9999000025', 'vk_17205258f906116680b9c506', 'XXXXXXXX9240', '1'),
('MMMDSY-SYN-000026', 'Charanjit Sharma', '02-10-1998', 'REF6364913', 'Sunam', '78916', 'Sangrur', 'VPO Ubhawal, Block Sunam, Distt Sangrur', '9999000026', 'vk_2594c6985f67512a481c7f2c', 'XXXXXXXX0044', '1'),
('MMMDSY-SYN-000027', 'Harpreet Sandhu', '05-10-1985', 'REF1818513', 'Ajnala', '94818', 'Amritsar', 'VPO Chamiari, Block Ajnala, Distt Amritsar', '9999000027', 'vk_5ff8cbdeed69db0244589e90', 'XXXXXXXX0004', '1'),
('MMMDSY-SYN-000028', 'Jasvir Sharma', '14-05-1954', 'REF5091801', 'Nakodar', '88363', 'Jalandhar', 'VPO Shankar Pind, Block Nakodar, Distt Jalandhar', '9999000028', 'vk_aeb41516ea333bec1e711d32', 'XXXXXXXX2646', '1'),
('MMMDSY-SYN-000029', 'Rupinder Rani', '12-01-1983', 'REF3653145', 'Rajpura', '48633', 'Patiala', 'VPO Bhedwal, Block Rajpura, Distt Patiala', '9999000029', 'vk_b67653e6c1b8eb255fa8a05b', 'XXXXXXXX3469', '1'),
('MMMDSY-SYN-000030', 'Charanjit Rani', '07-11-1984', 'REF8722114', 'Khanna', '33758', 'Ludhiana', 'VPO Rampur Kalan, Block Khanna, Distt Ludhiana', '9999000030', 'vk_f6d5d52965259330eebb91ff', 'XXXXXXXX9430', '1'),
('MMMDSY-SYN-000031', 'Balwinder Devi', '04-07-1949', 'REF8342224', 'Rampura', '70621', 'Bathinda', 'VPO Mehraj Kalan, Block Rampura, Distt Bathinda', '9999000054', 'vk_01062d5268182779fc3a8886', 'XXXXXXXX2499', '0'),
('MMMDSY-SYN-000032', 'Kamaljit Kaur', '03-08-1957', 'REF6589322', 'Rampura', '52678', 'Bathinda', 'VPO Mehraj Kalan, Block Rampura, Distt Bathinda', '9999000055', 'vk_b48531b6b4adc30dce77211d', 'XXXXXXXX9740', '0'),
('MMMDSY-SYN-000033', 'Pooja Devi', '16-01-1958', 'REF8885396', 'Nakodar', '36516', 'Jalandhar', 'VPO Shankar Pind, Block Nakodar, Distt Jalandhar', '9999000056', 'vk_530190d2592ab29ca83f39d5', NULL, '0');
  END IF;
END $seed$;
GRANT USAGE ON SCHEMA raw TO sdip_read;
GRANT SELECT ON raw.mmmdsy_full_enriched TO sdip_read;
COMMIT;
