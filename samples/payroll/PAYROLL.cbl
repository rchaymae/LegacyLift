      *================================================================*
      * PAYROLL - weekly payroll calculation                           *
      * Reads employee time records from standard input and prints    *
      * a pay statement line per employee plus run totals.            *
      *                                                                *
      * Input record (36 chars, line sequential):                      *
      *   cols  1- 5  EMP-ID      numeric                              *
      *   cols  6-25  EMP-NAME    text                                 *
      *   cols 26-30  HOURS       9(3)V99  (e.g. 04250 = 42.50 hours)  *
      *   cols 31-35  RATE        9(3)V99  (hourly rate or weekly pay) *
      *   col  36     PAY-TYPE    H = hourly, S = salaried             *
      *================================================================*
       IDENTIFICATION DIVISION.
       PROGRAM-ID. PAYROLL.

       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT EMP-FILE ASSIGN TO KEYBOARD
               ORGANIZATION IS LINE SEQUENTIAL.

       DATA DIVISION.
       FILE SECTION.
       FD  EMP-FILE.
       01  EMP-RECORD.
           05  EMP-ID              PIC 9(5).
           05  EMP-NAME            PIC X(20).
           05  EMP-HOURS           PIC 9(3)V99.
           05  EMP-RATE            PIC 9(3)V99.
           05  EMP-PAY-TYPE        PIC X.
               88  PAY-HOURLY      VALUE "H".
               88  PAY-SALARIED    VALUE "S".

       WORKING-STORAGE SECTION.
       01  WS-EOF                  PIC X VALUE "N".
           88  END-OF-FILE         VALUE "Y".
       01  WS-REGULAR-HOURS        PIC 9(3)V99 VALUE 40.
       01  WS-OT-MULTIPLIER        PIC 9V9     VALUE 1.5.
       01  WS-OT-HOURS             PIC 9(3)V99 VALUE ZERO.
       01  WS-GROSS                PIC 9(7)V99 COMP-3 VALUE ZERO.
       01  WS-TAX                  PIC 9(7)V99 COMP-3 VALUE ZERO.
       01  WS-NET                  PIC 9(7)V99 COMP-3 VALUE ZERO.
       01  WS-TAX-RATE             PIC V99     VALUE ZERO.
       01  WS-TOTALS.
           05  WS-COUNT-OK         PIC 9(5)    VALUE ZERO.
           05  WS-COUNT-REJECTED   PIC 9(5)    VALUE ZERO.
           05  WS-TOTAL-GROSS      PIC 9(9)V99 COMP-3 VALUE ZERO.
           05  WS-TOTAL-TAX        PIC 9(9)V99 COMP-3 VALUE ZERO.
           05  WS-TOTAL-NET        PIC 9(9)V99 COMP-3 VALUE ZERO.

       01  WS-PAY-LINE.
           05  PL-ID               PIC 9(5).
           05  FILLER              PIC X       VALUE SPACE.
           05  PL-NAME             PIC X(20).
           05  FILLER              PIC X(7)    VALUE " GROSS ".
           05  PL-GROSS            PIC Z,ZZZ,ZZ9.99.
           05  FILLER              PIC X(5)    VALUE " TAX ".
           05  PL-TAX              PIC Z,ZZZ,ZZ9.99.
           05  FILLER              PIC X(5)    VALUE " NET ".
           05  PL-NET              PIC Z,ZZZ,ZZ9.99.

       01  WS-REJECT-LINE.
           05  FILLER              PIC X(9)    VALUE "REJECTED ".
           05  RL-ID               PIC X(5).
           05  FILLER              PIC X(2)    VALUE ": ".
           05  RL-REASON           PIC X(30).

       01  WS-TOTAL-LINE.
           05  FILLER              PIC X(9)    VALUE "TOTALS   ".
           05  TL-COUNT            PIC ZZZZ9.
           05  FILLER              PIC X(7)    VALUE " PAID, ".
           05  TL-REJECTED         PIC ZZZZ9.
           05  FILLER              PIC X(10)   VALUE " REJECTED ".
           05  FILLER              PIC X(6)    VALUE "GROSS ".
           05  TL-GROSS            PIC ZZZ,ZZZ,ZZ9.99.
           05  FILLER              PIC X(5)    VALUE " TAX ".
           05  TL-TAX              PIC ZZZ,ZZZ,ZZ9.99.
           05  FILLER              PIC X(5)    VALUE " NET ".
           05  TL-NET              PIC ZZZ,ZZZ,ZZ9.99.

       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT EMP-FILE
           PERFORM READ-EMPLOYEE
           PERFORM PROCESS-EMPLOYEE UNTIL END-OF-FILE
           PERFORM PRINT-TOTALS
           CLOSE EMP-FILE
           STOP RUN.

       READ-EMPLOYEE.
           READ EMP-FILE
               AT END SET END-OF-FILE TO TRUE
           END-READ.

       PROCESS-EMPLOYEE.
           EVALUATE TRUE
               WHEN EMP-ID IS NOT NUMERIC
                   MOVE "INVALID EMPLOYEE ID" TO RL-REASON
                   PERFORM REJECT-RECORD
               WHEN EMP-HOURS IS NOT NUMERIC
                 OR EMP-RATE IS NOT NUMERIC
                   MOVE "INVALID HOURS OR RATE" TO RL-REASON
                   PERFORM REJECT-RECORD
               WHEN NOT PAY-HOURLY AND NOT PAY-SALARIED
                   MOVE "UNKNOWN PAY TYPE" TO RL-REASON
                   PERFORM REJECT-RECORD
               WHEN OTHER
                   PERFORM CALCULATE-PAY
                   PERFORM PRINT-PAY-LINE
           END-EVALUATE
           PERFORM READ-EMPLOYEE.

      * Business rule: hourly staff earn 1.5x their rate for every
      * hour above 40. Salaried staff earn their weekly pay as is.
       CALCULATE-PAY.
           IF PAY-SALARIED
               MOVE EMP-RATE TO WS-GROSS
           ELSE
               IF EMP-HOURS > WS-REGULAR-HOURS
                   SUBTRACT WS-REGULAR-HOURS FROM EMP-HOURS
                       GIVING WS-OT-HOURS
                   COMPUTE WS-GROSS ROUNDED =
                       (WS-REGULAR-HOURS * EMP-RATE)
                     + (WS-OT-HOURS * EMP-RATE * WS-OT-MULTIPLIER)
               ELSE
                   COMPUTE WS-GROSS ROUNDED = EMP-HOURS * EMP-RATE
               END-IF
           END-IF
      * Business rule: flat tax by gross bracket.
           EVALUATE TRUE
               WHEN WS-GROSS <= 500
                   MOVE .10 TO WS-TAX-RATE
               WHEN WS-GROSS <= 1500
                   MOVE .20 TO WS-TAX-RATE
               WHEN OTHER
                   MOVE .30 TO WS-TAX-RATE
           END-EVALUATE
           COMPUTE WS-TAX ROUNDED = WS-GROSS * WS-TAX-RATE
           COMPUTE WS-NET = WS-GROSS - WS-TAX
           ADD 1 TO WS-COUNT-OK
           ADD WS-GROSS TO WS-TOTAL-GROSS
           ADD WS-TAX TO WS-TOTAL-TAX
           ADD WS-NET TO WS-TOTAL-NET.

       PRINT-PAY-LINE.
           MOVE EMP-ID   TO PL-ID
           MOVE EMP-NAME TO PL-NAME
           MOVE WS-GROSS TO PL-GROSS
           MOVE WS-TAX   TO PL-TAX
           MOVE WS-NET   TO PL-NET
           DISPLAY WS-PAY-LINE.

       REJECT-RECORD.
           MOVE EMP-RECORD(1:5) TO RL-ID
           ADD 1 TO WS-COUNT-REJECTED
           DISPLAY WS-REJECT-LINE.

       PRINT-TOTALS.
           MOVE WS-COUNT-OK       TO TL-COUNT
           MOVE WS-COUNT-REJECTED TO TL-REJECTED
           MOVE WS-TOTAL-GROSS    TO TL-GROSS
           MOVE WS-TOTAL-TAX      TO TL-TAX
           MOVE WS-TOTAL-NET      TO TL-NET
           DISPLAY WS-TOTAL-LINE.
