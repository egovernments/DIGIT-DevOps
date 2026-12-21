-- Synthetic SDIP registry data for SQL Server (database ihrms) (egovernments/SDIP Phase-2/services/registry-demo/data,
-- generate_synthetic.py): every value is invented; no real person, Aadhaar, PAN or account appears.
-- Generated; do not edit by hand. Safe to repeat: tables are created if missing and filled only while empty.

SET NOCOUNT ON;
IF DB_ID('ihrms') IS NULL CREATE DATABASE ihrms;
GO
USE ihrms;
GO
IF OBJECT_ID(N'dbo.[employee_detail]', N'U') IS NULL
CREATE TABLE dbo.[employee_detail] (
  [StateID] NVARCHAR(50) NULL,
  [empcd] NVARCHAR(50) NULL,
  [deptid] NVARCHAR(50) NULL,
  [department] NVARCHAR(50) NULL,
  [officeid] BIGINT NULL,
  [office] NVARCHAR(70) NULL,
  [designation_code] NVARCHAR(50) NULL,
  [designation] NVARCHAR(50) NULL,
  [employee_name] NVARCHAR(50) NULL,
  [name_local] NVARCHAR(50) NULL,
  [father_husband_name] NVARCHAR(50) NULL,
  [dob] NVARCHAR(50) NULL,
  [gender] NVARCHAR(50) NULL,
  [caste] NVARCHAR(50) NULL,
  [religion] NVARCHAR(50) NULL,
  [blood_group] NVARCHAR(50) NULL,
  [marital_status_code] NVARCHAR(50) NULL,
  [marital_status] NVARCHAR(50) NULL,
  [date_of_joining] NVARCHAR(50) NULL,
  [date_of_retirement] NVARCHAR(50) NULL,
  [class] BIGINT NULL,
  [pan] NVARCHAR(50) NULL,
  [address] NVARCHAR(50) NULL,
  [house_no] NVARCHAR(50) NULL,
  [street_no] NVARCHAR(50) NULL,
  [village] NVARCHAR(50) NULL,
  [town] NVARCHAR(50) NULL,
  [block] NVARCHAR(50) NULL,
  [district_code] NVARCHAR(50) NULL,
  [district] NVARCHAR(50) NULL,
  [state] NVARCHAR(50) NULL,
  [pincode] NVARCHAR(50) NULL,
  [mobile] NVARCHAR(50) NULL,
  [phone] NVARCHAR(50) NULL,
  [email] NVARCHAR(50) NULL,
  [permanent_address] NVARCHAR(54) NULL,
  [permanent_pincode] NVARCHAR(50) NULL,
  [home_state_code] NVARCHAR(50) NULL,
  [home_state] NVARCHAR(50) NULL,
  [home_district_code] NVARCHAR(50) NULL,
  [home_district] NVARCHAR(50) NULL,
  [home_town] NVARCHAR(50) NULL
);
GO
IF NOT EXISTS (SELECT 1 FROM dbo.[employee_detail])
INSERT INTO dbo.[employee_detail] VALUES
(N'3', N'927413', N'PBD0014', N'School Education', 2509, N'School Education Office, Ludhiana', N'924', N'Junior Assistant', N'Rupinder Devi', NULL, N'Jagtar Singh', N'1989-09-11 00:00:00.000', N'F', N'General', N'Hindu', N'O+', N'2', N'Married', N'2016-07-01 00:00:00.000', N'2047-09-11 00:00:00.000', 4, N'XXXXX7423X', N'H.No 127, Sidhwan Khurd', N'47', NULL, N'Sidhwan Khurd', NULL, N'Jagraon', N'041', N'Ludhiana', N'Punjab', N'142026', N'9999000001', NULL, N'emp927413@example.invalid', N'VPO Sidhwan Khurd, Ludhiana', N'142026', N'03', N'Punjab', N'041', N'Ludhiana', N'Sidhwan Khurd'),
(N'3', N'857318', N'PBD0014', N'School Education', 3000, N'School Education Office, Ludhiana', N'434', N'Patwari', N'Ravinder Sandhu', NULL, N'Avtar Sharma', N'1989-06-03 00:00:00.000', N'F', N'SC', N'Sikh', N'B-', N'1', N'Unmarried', N'2016-07-01 00:00:00.000', N'2047-06-03 00:00:00.000', 4, N'XXXXX2274X', N'H.No 335, Rampur Kalan', N'152', NULL, N'Rampur Kalan', NULL, N'Khanna', N'041', N'Ludhiana', N'Punjab', N'141401', N'9999000002', NULL, N'emp857318@example.invalid', N'VPO Rampur Kalan, Ludhiana', N'141401', N'03', N'Punjab', N'041', N'Ludhiana', N'Rampur Kalan'),
(N'3', N'244603', N'PBD0018', N'Rural Development', 9705, N'Rural Development Office, Jalandhar', N'443', N'ETT Teacher', N'Rajinder Gill', NULL, N'Ramesh Sharma', NULL, N'F', N'General', N'Sikh', N'AB+', N'2', N'Married', N'1997-07-01 00:00:00.000', N'2030-04-11 00:00:00.000', 2, N'XXXXX6230X', N'H.No 307, Shankar Pind', N'277', NULL, N'Shankar Pind', NULL, N'Nakodar', N'037', N'Jalandhar', N'Punjab', N'144040', N'9999000003', NULL, N'emp244603@example.invalid', N'VPO Shankar Pind, Jalandhar', N'144040', N'03', N'Punjab', N'037', N'Jalandhar', N'Shankar Pind'),
(N'3', N'248315', N'PBD0033', N'Police', 5835, N'Police Office, Ludhiana', N'545', N'Patwari', N'Bhupinder Sharma', NULL, N'Jagtar Sharma', NULL, N'M', N'SC', N'Hindu', N'B-', N'2', N'Married', N'2024-07-01 00:00:00.000', N'2052-03-28 00:00:00.000', 3, N'XXXXX9149X', N'H.No 359, Sidhwan Khurd', N'207', NULL, N'Sidhwan Khurd', NULL, N'Jagraon', N'041', N'Ludhiana', N'Punjab', N'142026', N'9999000031', NULL, N'emp248315@example.invalid', N'VPO Sidhwan Khurd, Ludhiana', N'142026', N'03', N'Punjab', N'041', N'Ludhiana', N'Sidhwan Khurd'),
(N'3', N'495469', N'PBD0007', N'Revenue', 5725, N'Revenue Office, Sangrur', N'417', N'Clerk', N'Surjit Gill', NULL, N'Gurmail Sharma', N'1988-07-11 00:00:00.000', N'M', N'SC', N'Sikh', N'A+', N'2', N'Married', N'2015-07-01 00:00:00.000', N'2046-07-11 00:00:00.000', 2, N'XXXXX1694X', N'H.No 332, Ubhawal', N'70', NULL, N'Ubhawal', NULL, N'Sunam', N'046', N'Sangrur', N'Punjab', N'148028', N'9999000032', NULL, N'emp495469@example.invalid', N'VPO Ubhawal, Sangrur', N'148028', N'03', N'Punjab', N'046', N'Sangrur', N'Ubhawal'),
(N'3', N'809671', N'PBD0007', N'Revenue', 5095, N'Revenue Office, Amritsar', N'715', N'ETT Teacher', N'Pooja Kaur', NULL, N'Tarsem Kumar', N'1970-05-23 00:00:00.000', N'F', N'BC', N'Sikh', N'B-', N'1', N'Unmarried', N'1998-07-01 00:00:00.000', N'2028-05-23 00:00:00.000', 4, N'XXXXX9010X', N'H.No 246, Chamiari', N'14', NULL, N'Chamiari', NULL, N'Ajnala', N'028', N'Amritsar', N'Punjab', N'143102', N'9999000033', NULL, N'emp809671@example.invalid', N'VPO Chamiari, Amritsar', N'143102', N'03', N'Punjab', N'028', N'Amritsar', N'Chamiari'),
(N'3', N'105714', N'PBD0018', N'Rural Development', 9263, N'Rural Development Office, Bathinda', N'696', N'Junior Assistant', N'Bhupinder Kumar', NULL, N'Ramesh Sharma', NULL, N'M', N'BC', N'Hindu', N'O+', N'2', N'Married', N'2008-07-01 00:00:00.000', N'2040-01-14 00:00:00.000', 3, N'XXXXX9430X', N'H.No 127, Mehraj Kalan', N'97', NULL, N'Mehraj Kalan', NULL, N'Rampura', N'036', N'Bathinda', N'Punjab', N'151103', N'9999000034', NULL, N'emp105714@example.invalid', N'VPO Mehraj Kalan, Bathinda', N'151103', N'03', N'Punjab', N'036', N'Bathinda', N'Mehraj Kalan'),
(N'3', N'662046', N'PBD0018', N'Rural Development', 7517, N'Rural Development Office, Jalandhar', N'719', N'Patwari', N'Sarabjit Kaur', NULL, N'Harbhajan Singh', N'1980-07-07 00:00:00.000', N'F', N'SC', N'Sikh', N'AB+', N'1', N'Unmarried', N'2007-07-01 00:00:00.000', N'2038-07-07 00:00:00.000', 4, N'XXXXX9098X', N'H.No 72, Shankar Pind', N'352', NULL, N'Shankar Pind', NULL, N'Nakodar', N'037', N'Jalandhar', N'Punjab', N'144040', N'9999000035', NULL, N'emp662046@example.invalid', N'VPO Shankar Pind, Jalandhar', N'144040', N'03', N'Punjab', N'037', N'Jalandhar', N'Shankar Pind'),
(N'3', N'886188', N'PBD0033', N'Police', 4387, N'Police Office, Ludhiana', N'984', N'Junior Assistant', N'Harbhajan Kumar', NULL, N'Harbhajan Kumar', NULL, N'M', N'BC', N'Sikh', N'B+', N'2', N'Married', N'1995-07-01 00:00:00.000', N'2023-02-14 00:00:00.000', 2, N'XXXXX8958X', N'H.No 210, Sidhwan Khurd', N'398', NULL, N'Sidhwan Khurd', NULL, N'Jagraon', N'041', N'Ludhiana', N'Punjab', N'142026', N'9999000036', NULL, N'emp886188@example.invalid', N'VPO Sidhwan Khurd, Ludhiana', N'142026', N'03', N'Punjab', N'041', N'Ludhiana', N'Sidhwan Khurd'),
(N'3', N'979559', N'PBD0018', N'Rural Development', 9863, N'Rural Development Office, Patiala', N'694', N'Junior Assistant', N'Paramjit Sandhu', NULL, N'Ramesh Kumar', N'1958-03-21 00:00:00.000', N'F', N'BC', N'Hindu', N'A+', N'2', N'Married', N'1983-07-01 00:00:00.000', N'2016-03-21 00:00:00.000', 3, N'XXXXX9274X', N'H.No 320, Bhedwal', N'253', NULL, N'Bhedwal', NULL, N'Rajpura', N'045', N'Patiala', N'Punjab', N'140401', N'9999000050', NULL, N'emp979559@example.invalid', N'VPO Bhedwal, Patiala', N'140401', N'03', N'Punjab', N'045', N'Patiala', N'Bhedwal'),
(N'3', N'299552', N'PBD0007', N'Revenue', 1860, N'Revenue Office, Sangrur', N'757', N'ETT Teacher', N'Kulwant Devi', NULL, N'Baldev Singh', N'1983-05-17 00:00:00.000', N'F', N'General', N'Sikh', N'A+', N'2', N'Married', N'2008-07-01 00:00:00.000', N'2041-05-17 00:00:00.000', 2, N'XXXXX8219X', N'H.No 188, Ubhawal', N'144', NULL, N'Ubhawal', NULL, N'Sunam', N'046', N'Sangrur', N'Punjab', N'148028', N'9999000048', NULL, N'emp299552@example.invalid', N'VPO Ubhawal, Sangrur', N'148028', N'03', N'Punjab', N'046', N'Sangrur', N'Ubhawal'),
(N'3', N'606282', N'PBD0014', N'School Education', 4201, N'School Education Office, Patiala', N'589', N'ETT Teacher', N'Harpreet Devi', NULL, N'Avtar Singh', N'1974-12-08 00:00:00.000', N'F', N'BC', N'Hindu', N'A+', N'2', N'Married', N'2002-07-01 00:00:00.000', N'2032-12-08 00:00:00.000', 3, N'XXXXX6806X', N'H.No 371, Dhingi Majra', N'44', NULL, N'Dhingi Majra', NULL, N'Nabha', N'045', N'Patiala', N'Punjab', N'147201', N'9999000049', NULL, N'emp606282@example.invalid', N'VPO Dhingi Majra, Patiala', N'147201', N'03', N'Punjab', N'045', N'Patiala', N'Dhingi Majra'),
(N'3', N'762050', N'PBD0033', N'Police', 8597, N'Police Office, Ludhiana', N'834', N'Panchayat Secretary', N'Gurdev Kumar', NULL, N'Joginder Singh', NULL, N'M', N'BC', N'Hindu', N'A+', N'1', N'Unmarried', N'2015-07-01 00:00:00.000', N'2048-03-06 00:00:00.000', 4, N'XXXXX0266X', N'H.No 216, Sidhwan Khurd', N'239', NULL, N'Sidhwan Khurd', NULL, N'Jagraon', N'041', N'Ludhiana', N'Punjab', N'142026', NULL, NULL, N'emp762050@example.invalid', N'VPO Sidhwan Khurd, Ludhiana', N'142026', N'03', N'Punjab', N'041', N'Ludhiana', N'Sidhwan Khurd'),
(N'3', N'615563', N'PBD0018', N'Rural Development', 5785, N'Rural Development Office, Amritsar', N'641', N'Clerk', N'Mohinder Kumar', NULL, N'Bhupinder Singh', N'1984-07-14 00:00:00.000', N'M', N'BC', N'Hindu', N'B+', N'2', N'Married', N'2009-07-01 00:00:00.000', N'2042-07-14 00:00:00.000', 3, N'XXXXX3779X', N'H.No 167, Chamiari', N'345', NULL, N'Chamiari', NULL, N'Ajnala', N'028', N'Amritsar', N'Haryana', N'143102', N'9999000057', NULL, N'emp615563@example.invalid', N'VPO Chamiari, Amritsar', N'143102', N'07', N'Haryana', N'028', NULL, NULL),
(N'3', N'157749', N'PBD0007', N'Revenue', 7745, N'Revenue Office, Patiala', N'638', N'Clerk', N'NA', NULL, N'Surjit Singh', N'1992-12-27 00:00:00.000', N'M', N'General', N'Hindu', N'A+', N'2', N'Married', N'2017-07-01 00:00:00.000', N'2050-12-27 00:00:00.000', 3, N'XXXXX5652X', N'H.No 137, Dhingi Majra', N'284', NULL, N'Dhingi Majra', NULL, N'Nabha', N'045', N'Patiala', N'Punjab', N'147201', N'9999000058', NULL, N'emp157749@example.invalid', N'VPO Dhingi Majra, Patiala', N'147201', N'03', N'Punjab', N'045', N'Patiala', N'Dhingi Majra');
GO
