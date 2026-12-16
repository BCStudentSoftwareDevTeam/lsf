-- This is where new changes go while in development
ALTER TABLE emailtracker ALTER COLUMN `subject` SET DEFAULT '';

ALTER TABLE `emailtracker` ADD `template_id` int NOT NULL DEFAULT 0;
ALTER TABLE `emailtracker` ADD `recipientEmails` varchar(255) NOT NULL DEFAULT '';
ALTER TABLE `emailtracker` ADD `body` varchar(255) NOT NULL DEFAULT '';


ALTER TABLE `student` ADD `isActive` TINYINT(1) NOT NULL DEFAULT 0;
ALTER TABLE `laborreleaseform` ADD COLUMN `contactPerson_id` INT NULL;
ALTER TABLE `laborreleaseform` ADD CONSTRAINT `laborreleaseform_contactPerson_id_fk` FOREIGN KEY (`contactPerson_id`) REFERENCES `user` (`userID`);

--
-- Table structure for table `activeposition`
--
DROP TABLE IF EXISTS `activeposition`;
CREATE TABLE `activeposition` (
    `id` int NOT NULL AUTO_INCREMENT,
    `department_id` int NOT NULL,
    `POSN_TITLE` varchar(255) NOT NULL,
    `POSN_CODE` varchar(255) NOT NULL,
    `WLS` varchar(255) NULL,
    PRIMARY KEY (`id`),
    CONSTRAINT `activeposition_ibfk_1` FOREIGN KEY (`department_id`) REFERENCES `department` (`departmentID`) ON UPDATE RESTRICT
) ENGINE=InnoDB AUTO_INCREMENT=9283 DEFAULT CHARSET=latin1;
