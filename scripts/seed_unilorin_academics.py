
"""DEV ONLY: Safely seed the UNILORIN faculty and department catalogue.

Default behaviour:
- Dry-run only; no database changes are committed.
- Existing records are preserved.
- Existing programmes and levels are never modified.
- Only the local campusos development database is accepted.

To commit changes, explicitly pass --apply.
"""

import argparse
import os
import re
import sys
import unicodedata
from pathlib import Path

# Ensure the project root is available for imports.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy.engine import make_url

from app import create_app
from app.extensions import db
from app.models import University, Campus, Faculty, Department


CATALOGUE = {
    "Faculty of Agriculture": [
        "Agricultural Economics and Farm Management",
        "Crop Protection",
        "Aquaculture and Fisheries",
        "Animal Production",
        "Agronomy",
        "Forestry Resources Management",
        "Home Economics and Food Science",
        "Agricultural Extension and Community Development",
    ],
    "Faculty of Arts": [
        "Arabic and Transnational Studies",
        "English",
        "French",
        "History and International Studies",
        "Linguistics and Nigerian Languages",
        "Religion",
        "Performing Arts",
    ],
    "Faculty of Communication and Information Sciences": [
        "Computer Science",
        "Information Technology",
        "Library and Information Science",
        "Mass Communication",
        "Telecommunication Science",
    ],
    "Faculty of Education": [
        "Adult and Primary Education",
        "Arts Education",
        "Educational Guidance and Counselling",
        "Educational Management",
        "Educational Technology",
        "Health Promotion and Environmental Health Education",
        "Human Kinetics and Health Education",
        "Science Education",
        "Social Sciences Education",
    ],
    "Faculty of Engineering and Technology": [
        "Agricultural and Biosystems Engineering",
        "Biomedical Engineering",
        "Chemical Engineering",
        "Civil Engineering",
        "Computer Engineering",
        "Electrical and Electronics Engineering",
        "Food and Bioprocess Engineering",
        "Materials and Metallurgical Engineering",
        "Mechanical Engineering",
        "Water Resources and Environmental Engineering",
    ],
    "Faculty of Environmental Sciences": [
        "Architecture",
        "Estate Management",
        "Quantity Surveying",
        "Surveying and Geo-Informatics",
        "Urban and Regional Planning",
    ],
    "Faculty of Law": [
        "Business Law",
        "Islamic Law",
        "Jurisprudence and International Law",
        "Private and Property Law",
        "Public Law",
    ],
    "Faculty of Life Sciences": [
        "Biochemistry",
        "Microbiology",
        "Optometry and Vision Science",
        "Plant Biology",
        "Zoology",
    ],
    "Faculty of Management Sciences": [
        "Accounting",
        "Business Administration",
        "Finance",
        "Industrial Relations and Personnel Management",
        "Marketing",
        "Public Administration",
    ],
    "Faculty of Pharmaceutical Sciences": [
        "Clinical Pharmacy and Pharmacy Practice",
        "Pharmaceutical and Medicinal Chemistry",
        "Pharmaceutical Microbiology and Biotechnology",
        "Pharmaceutics and Industrial Pharmacy",
        "Pharmacognosy and Drug Development",
        "Pharmacology and Toxicology",
    ],
    "Faculty of Physical Sciences": [
        "Chemistry",
        "Geology and Mineral Science",
        "Geophysics",
        "Industrial Chemistry",
        "Mathematics",
        "Physics",
        "Statistics",
    ],
    "Faculty of Social Sciences": [
        "Criminology and Security Studies",
        "Economics",
        "Geography and Environmental Management",
        "Political Science",
        "Psychology",
        "Social Work",
        "Sociology",
    ],
    "Faculty of Veterinary Medicine": [
        "Veterinary Anatomy",
        "Veterinary Medicine",
        "Veterinary Microbiology",
        "Veterinary Parasitology and Entomology",
        "Veterinary Pathology",
        "Veterinary Pharmacology and Toxicology",
        "Veterinary Physiology and Biochemistry",
        "Veterinary Public Health and Preventive Medicine",
        "Veterinary Surgery and Radiology",
        "Theriogenology and Production",
    ],
    "Faculty of Basic Medical Sciences": [
        "Anatomy",
        "Medical Biochemistry",
        "Physiology",
    ],
    "Faculty of Basic Clinical Sciences": [
        "Chemical Pathology and Immunology",
        "Haematology and Blood Transfusion",
        "Medical Microbiology and Parasitology",
        "Pharmacology and Therapeutics",
        "Physiotherapy",
        "Medical Laboratory Science",
        "Medical Radiography",
        "Pathology",
    ],
    "Faculty of Clinical Sciences": [
        "Anaesthesia",
        "Behavioural Science",
        "Dentistry",
        "Epidemiology and Community Health",
        "Family Medicine",
        "Medicine",
        "Nursing Science",
        "Obstetrics and Gynaecology",
        "Ophthalmology",
        "Otorhinolaryngology",
        "Paediatrics and Child Health",
        "Radiology",
        "Surgery",
    ],
}


FACULTY_CODES = {
    "Faculty of Agriculture": "AGR",
    "Faculty of Arts": "ART",
    "Faculty of Communication and Information Sciences": "CIS",
    "Faculty of Education": "EDU",
    "Faculty of Engineering and Technology": "FET",
    "Faculty of Environmental Sciences": "ENV",
    "Faculty of Law": "LAW",
    "Faculty of Life Sciences": "LFS",
    "Faculty of Management Sciences": "MGS",
    "Faculty of Pharmaceutical Sciences": "PHS",
    "Faculty of Physical Sciences": "PYS",
    "Faculty of Social Sciences": "SOC",
    "Faculty of Veterinary Medicine": "VET",
    "Faculty of Basic Medical Sciences": "BMS",
    "Faculty of Basic Clinical Sciences": "BCS",
    "Faculty of Clinical Sciences": "CLS",
}


def normalize(value):
    value = unicodedata.normalize("NFKD", value)
    value = value.encode("ascii", "ignore").decode("ascii")
    value = value.casefold().replace("&", " and ")
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return " ".join(value.split())


def find_existing(model, rows, field, name):
    target = normalize(name)

    matches = [
        row for row in rows
        if normalize(getattr(row, field) or "") == target
    ]

    if len(matches) > 1:
        raise RuntimeError(
            f"Multiple existing {model.__name__} records match: {name}"
        )

    return matches[0] if matches else None


def main():
    parser = argparse.ArgumentParser(
        description="Seed the UNILORIN academic catalogue."
    )

    parser.add_argument(
        "--apply",
        action="store_true",
        help="Commit changes. Without this flag, only preview changes.",
    )

    args = parser.parse_args()

    if os.getenv("FLASK_ENV") != "development":
        raise RuntimeError(
            "Refusing to run. Set FLASK_ENV=development first."
        )

    app = create_app()

    with app.app_context():
        database_uri = app.config.get("SQLALCHEMY_DATABASE_URI")

        if not database_uri:
            raise RuntimeError(
                "Database URL is missing. No records were changed."
            )

        database_url = make_url(database_uri)

        if (
            database_url.host not in {"localhost", "127.0.0.1"}
            or database_url.database != "campusos"
        ):
            raise RuntimeError(
                "Refusing to run: expected the local campusos database. "
                f"Detected host={database_url.host!r}, "
                f"database={database_url.database!r}."
            )

        university = University.query.filter_by(
            slug="unilorin"
        ).first()

        if university is None:
            raise RuntimeError(
                "UNILORIN was not found. No records were changed."
            )

        campus = Campus.query.filter_by(
            university_id=university.id,
            slug="main",
        ).first()

        if campus is None:
            raise RuntimeError(
                "UNILORIN Main Campus was not found. No records were changed."
            )

        created_faculties = 0
        existing_faculties = 0
        created_departments = 0
        existing_departments = 0

        try:
            faculties = Faculty.query.filter_by(
                campus_id=campus.id
            ).all()

            print("\nUNILORIN ACADEMIC CATALOGUE")
            print("=" * 45)

            for faculty_name, department_names in CATALOGUE.items():
                faculty = find_existing(
                    Faculty,
                    faculties,
                    "name",
                    faculty_name,
                )

                if faculty is None:
                    faculty = Faculty(
                        campus_id=campus.id,
                        name=faculty_name,
                        code=FACULTY_CODES[faculty_name],
                    )

                    db.session.add(faculty)
                    db.session.flush()

                    faculties.append(faculty)
                    created_faculties += 1

                    print(f"\n+ Faculty: {faculty_name}")

                else:
                    existing_faculties += 1
                    print(f"\n= Faculty: {faculty_name}")

                departments = Department.query.filter_by(
                    faculty_id=faculty.id
                ).all()

                for department_name in department_names:
                    department = find_existing(
                        Department,
                        departments,
                        "name",
                        department_name,
                    )

                    if department is None:
                        department = Department(
                            faculty_id=faculty.id,
                            name=department_name,
                        )

                        db.session.add(department)
                        departments.append(department)
                        created_departments += 1

                        print(f"    + {department_name}")

                    else:
                        existing_departments += 1

            print("\n" + "=" * 45)
            print("SEED SUMMARY")
            print("=" * 45)
            print(f"Faculties to create:       {created_faculties}")
            print(f"Faculties already present: {existing_faculties}")
            print(f"Departments to create:    {created_departments}")
            print(f"Departments already present: {existing_departments}")
            print(
                "Total departments in draft catalogue: "
                f"{sum(len(items) for items in CATALOGUE.values())}"
            )

            if args.apply:
                db.session.commit()
                print("\nSUCCESS: Changes committed to the local database.")
            else:
                db.session.rollback()
                print("\nDRY RUN: No database changes were committed.")
                print("Run with --apply only after reviewing the catalogue.")

        except Exception:
            db.session.rollback()
            raise


if __name__ == "__main__":
    main()
