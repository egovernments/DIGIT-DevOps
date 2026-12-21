-- Synthetic SDIP registry data for Oracle (FREEPDB1, the app user's schema) (egovernments/SDIP Phase-2/services/registry-demo/data,
-- generate_synthetic.py): every value is invented; no real person, Aadhaar, PAN or account appears.
-- Generated; do not edit by hand. Safe to repeat: tables are created if missing and filled only while empty.

WHENEVER SQLERROR EXIT FAILURE
SET FEEDBACK OFF DEFINE OFF
DECLARE n NUMBER;
BEGIN
  SELECT COUNT(*) INTO n FROM user_tables WHERE table_name = 'PENSION_DATA';
  IF n = 0 THEN EXECUTE IMMEDIATE q'[CREATE TABLE PENSION_DATA (
  PPO_NO VARCHAR2(52 CHAR),
  NAME VARCHAR2(60 CHAR),
  EMP_CODE VARCHAR2(50 CHAR),
  CONTACT_NO VARCHAR2(50 CHAR),
  EMAIL VARCHAR2(50 CHAR),
  RESIDENTIAL_ADDRESS VARCHAR2(64 CHAR),
  TREASURY_NAME VARCHAR2(68 CHAR),
  GENDER VARCHAR2(50 CHAR),
  FATHER_HUSBAND_NAME VARCHAR2(64 CHAR),
  DATE_OF_BIRTH VARCHAR2(50 CHAR),
  DESIGNATION_NAME VARCHAR2(76 CHAR),
  DEPARTMENT_NAME VARCHAR2(68 CHAR),
  OFFICE_NAME VARCHAR2(60 CHAR),
  IFSC_CODE VARCHAR2(50 CHAR),
  IS_KYC_COMPLETED VARCHAR2(50 CHAR),
  PEN_IS_NRI VARCHAR2(50 CHAR)
)]'; END IF;
END;
/
DECLARE n NUMBER;
BEGIN
  SELECT COUNT(*) INTO n FROM PENSION_DATA;
  IF n = 0 THEN
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/74688', 'Pooja Rani', NULL, '9999000004', NULL, 'Bathinda, Punjab', 'Bathinda Treasury', 'F', 'Sunil Sharma', '12-06-1966', 'Patwari', 'School Education', 'Bathinda Office', 'SYNB0547699', 'Y', 'N');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/47288', 'Seema Rani', NULL, '9999000005', NULL, 'Bathinda, Punjab', 'Bathinda Treasury', 'F', 'Satnam Kumar', '06-07-1981', 'Constable', 'School Education', 'Bathinda Office', 'SYNB0283073', 'N', 'N');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/81147', 'Kamaljit Sandhu', NULL, '9999000006', NULL, 'Patiala, Punjab', 'Patiala Treasury', 'F', 'Joginder Singh', '28-03-1980', 'Clerk', 'School Education', 'Patiala Office', 'SYNB0476377', 'Y', 'N');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/66904', 'Kamaljit Sharma', NULL, '9999000007', NULL, 'Bathinda, Punjab', 'Bathinda Treasury', 'F', 'Joginder Singh', '01-07-1991', 'Constable', 'Police', 'Bathinda Office', 'SYNB0787715', 'Y', 'N');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/98900', 'Harbhajan Kumar', '886188', NULL, NULL, 'Ludhiana, Punjab', 'Ludhiana Treasury', 'M', 'Harbhajan Kumar', '14-02-1965', 'Junior Assistant', 'Police', 'Ludhiana Office', 'SYNB0702270', 'N', 'N');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/37117', 'Paramjit Sandhu', '979559', NULL, NULL, 'Patiala, Punjab', 'Patiala Treasury', 'F', 'Ramesh Kumar', '21-03-1958', 'Junior Assistant', 'Rural Development', 'Patiala Office', 'SYNB0102830', 'N', 'N');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/39232', 'Manjit Devi', NULL, '9999000038', NULL, 'Patiala, Punjab', 'Patiala Treasury', 'F', 'Jagtar Singh', '29-12-1948', 'Patwari', 'Rural Development', 'Patiala Office', 'SYNB0411342', 'Y', 'N');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/67144', 'Neelam Devi', NULL, NULL, NULL, 'Patiala, Punjab', 'Patiala Treasury', 'F', 'Tarsem Sharma', '10-02-1947', 'Patwari', 'Revenue', 'Patiala Office', 'SYNB0441195', 'N', 'N');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/54438', 'Bhupinder Gill', NULL, '9999000040', NULL, 'Ludhiana, Punjab', 'Ludhiana Treasury', 'M', 'Joginder Kumar', '20-03-1949', 'ETT Teacher', 'Revenue', 'Ludhiana Office', 'SYNB0794270', 'N', 'N');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/84674', 'Jaswinder Devi', NULL, '9999000041', NULL, 'Ludhiana, Punjab', 'Ludhiana Treasury', 'F', 'Lakhwinder Singh', '23-03-1947', 'Staff Nurse', 'School Education', 'Ludhiana Office', 'SYNB0973380', 'Y', 'N');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/44411', 'Baljit Sharma', NULL, '9999000051', NULL, 'Ludhiana, Punjab', 'Ludhiana Treasury', 'F', 'Rakesh Kumar', '15-02-1953', 'Panchayat Secretary', 'Revenue', 'Ludhiana Office', 'SYNB0765145', 'N', 'N');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/15315', 'Parminder Gill', NULL, '9999000052', NULL, 'Ludhiana, Punjab', 'Ludhiana Treasury', 'F', 'Rakesh Singh', '07-02-1959', 'ETT Teacher', 'Rural Development', 'Ludhiana Office', 'SYNB0444940', 'N', 'N');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/73163', 'Neelam Kaur', NULL, NULL, NULL, 'Ludhiana, Punjab', 'Ludhiana Treasury', 'F', 'Surjit Singh', '28-08-1947', 'Lecturer', 'Revenue', 'Ludhiana Office', 'SYNB0207178', 'N', 'N');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/33084', 'Bhupinder Singh', NULL, NULL, NULL, 'Abroad', 'Patiala Treasury', 'M', 'Darshan Singh', '25-12-1960', 'Staff Nurse', 'Revenue', 'Patiala Office', 'SYNB0959635', 'N', 'Y');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/22422', 'Inderjit Kaur', NULL, NULL, NULL, 'Patiala, Punjab', 'Patiala Treasury', 'F', NULL, NULL, 'Panchayat Secretary', 'School Education', 'Patiala Office', 'SYNB0918827', 'N', 'N');
    INSERT INTO PENSION_DATA VALUES ('PPO/SYN/67144', 'Mohinder Kumar', NULL, '9999000059', NULL, 'Patiala, Punjab', 'Patiala Treasury', 'M', 'Darshan Kumar', '15-01-1947', 'Junior Assistant', 'School Education', 'Patiala Office', 'SYNB0240118', 'N', 'N');
    COMMIT;
  END IF;
END;
/
DECLARE n NUMBER;
BEGIN
  SELECT COUNT(*) INTO n FROM user_tables WHERE table_name = 'PSP_PENSIONERS';
  IF n = 0 THEN EXECUTE IMMEDIATE q'[CREATE TABLE PSP_PENSIONERS (
  FILE_NAME VARCHAR2(104 CHAR),
  LOGIN_ID VARCHAR2(50 CHAR),
  PPO_NO VARCHAR2(52 CHAR),
  NAME VARCHAR2(60 CHAR),
  VERIFY_UID_NAME VARCHAR2(60 CHAR),
  GENDER VARCHAR2(50 CHAR),
  DATE_OF_BIRTH VARCHAR2(50 CHAR),
  FATHER_HUSBAND_NAME VARCHAR2(64 CHAR),
  TREASURY VARCHAR2(68 CHAR),
  BANK_IFSC_CODE VARCHAR2(50 CHAR),
  BANK_ACCOUNT_NO VARCHAR2(50 CHAR),
  MOBILE_NO VARCHAR2(50 CHAR),
  UID_NUMBER VARCHAR2(50 CHAR)
)]'; END IF;
END;
/
DECLARE n NUMBER;
BEGIN
  SELECT COUNT(*) INTO n FROM PSP_PENSIONERS;
  IF n = 0 THEN
    INSERT INTO PSP_PENSIONERS VALUES ('psp_extract_synthetic.xlsx', 'PSP163960', 'PPO/SYN/74688', 'Pooja Rani', 'POOJA RANI', 'F', '12-06-1966', 'Sunil Sharma', 'Bathinda Treasury', 'SYNB0154386', 'XXXXXXXX5486', '9999000004', 'XXXXXXXX6750');
    INSERT INTO PSP_PENSIONERS VALUES ('psp_extract_synthetic.xlsx', 'PSP561388', 'PPO/SYN/81147', 'Kamaljit Sandhu', 'KAMALJIT SANDHU', 'F', '28-03-1980', 'Joginder Singh', 'Patiala Treasury', 'SYNB0377937', 'XXXXXXXX9270', '9999000006', 'XXXXXXXX8100');
    INSERT INTO PSP_PENSIONERS VALUES ('psp_extract_synthetic.xlsx', 'PSP723288', 'PPO/SYN/66904', 'Kamaljit Sharma', 'KAMALJIT SHARMA', 'F', '01-07-1991', 'Joginder Singh', 'Bathinda Treasury', 'SYNB0463729', 'XXXXXXXX6994', '9999000007', 'XXXXXXXX1419');
    INSERT INTO PSP_PENSIONERS VALUES ('psp_extract_synthetic.xlsx', 'PSP933117', 'PPO/SYN/39232', 'Manjit Devi', 'MANJIT DEVI', 'F', '29-12-1948', 'Jagtar Singh', 'Patiala Treasury', 'SYNB0348083', 'XXXXXXXX9842', '9999000038', 'XXXXXXXX2052');
    INSERT INTO PSP_PENSIONERS VALUES ('psp_extract_synthetic.xlsx', 'PSP871212', 'PPO/SYN/84674', 'Jaswinder Devi', 'JASWINDER DEVI', 'F', '23-03-1947', 'Lakhwinder Singh', 'Ludhiana Treasury', 'SYNB0757109', 'XXXXXXXX0398', '9999000041', 'XXXXXXXX6151');
    COMMIT;
  END IF;
END;
/
EXIT
