# Part of Polimex Modules. See LICENSE file for full copyright and licensing details.
"""The numbers of commands already written, as the module reads them.

They were written in decimal digits and are read as hex: the opening time of
the door of reader 3 (line 11) and reader 4 (line 15) went to lines 17 and 21.
Those over are renumbered too: a failed command is sent again only when nothing
newer was asked about the same.

An older module (10.3) takes the whole table line by line, with right numbers:
there line 11 is a true 17. Such a batch is known by its line 0A, and what is
left of one by holding what line 17 of the controller's table holds.

An output switched on for "99" and not delivered stays as it is, 153 seconds:
the row does not say whether the door was to stay unlocked or to open for 99
seconds, and the second must not leave it open.
"""


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE hr_rfid_command c
           SET cmd_data = CASE left(c.cmd_data, 2) WHEN '11' THEN '0B' ELSE '0F' END
                          || substr(c.cmd_data, 3)
         WHERE c.cmd = 'D9'
           AND length(c.cmd_data) = 18
           AND left(c.cmd_data, 2) IN ('11', '15')
           AND NOT EXISTS (
               SELECT 1
                 FROM hr_rfid_command s
                WHERE s.controller_id = c.controller_id
                  AND s.cmd = 'D9'
                  AND s.create_date = c.create_date
                  AND s.cmd_data LIKE '0A%%')
           AND NOT EXISTS (
               SELECT 1
                 FROM hr_rfid_ctrl t
                WHERE t.id = c.controller_id
                  AND lower(substr(c.cmd_data, 3)) = lower(substr(
                      t.io_table, CASE left(c.cmd_data, 2) WHEN '11' THEN 257 ELSE 321 END, 16))
                  AND lower(substr(c.cmd_data, 3)) <> lower(substr(
                      t.io_table, CASE left(c.cmd_data, 2) WHEN '11' THEN 161 ELSE 225 END, 16)))
        """
    )
    cr.execute(
        """
        UPDATE hr_rfid_command c
           SET cmd_data = left(c.cmd_data, 4)
                          || CASE WHEN substr(c.cmd_data, 3, 2) = '01'
                                    AND ctrl.hw_version IN ('6', '8', '12')
                                  THEN '63' ELSE '00' END
          FROM hr_rfid_ctrl ctrl
         WHERE ctrl.id = c.controller_id
           AND c.cmd = 'DB'
           AND length(c.cmd_data) = 6
           AND right(c.cmd_data, 2) = '99'
           AND (substr(c.cmd_data, 3, 2) = '00'
                OR substr(c.cmd_data, 3, 2) = '01' AND c.status = 'Success')
           AND c.single_attempt IS NOT TRUE
        """
    )
