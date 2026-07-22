"""Unit tests for the deterministic free-tier guardrail."""

from infragen.tools.free_tier import audit_hcl


def test_t2_micro_passes():
    hcl = """
    resource "aws_instance" "web" {
      ami           = "ami-12345678"
      instance_type = "t2.micro"
    }
    """
    result = audit_hcl(hcl)
    assert result.passed
    assert result.findings == []


def test_large_instance_flagged_with_suggestion():
    hcl = """
    resource "aws_instance" "web" {
      ami           = "ami-12345678"
      instance_type = "m5.4xlarge"
    }
    """
    result = audit_hcl(hcl)
    assert not result.passed
    violation = result.violations[0]
    assert violation.resource_address == "aws_instance.web"
    assert violation.actual_value == "m5.4xlarge"
    assert violation.suggestion == "t3.micro"


def test_paid_rds_class_flagged():
    hcl = """
    resource "aws_db_instance" "db" {
      engine         = "postgres"
      instance_class = "db.r5.xlarge"
    }
    """
    result = audit_hcl(hcl)
    assert not result.passed
    assert result.violations[0].suggestion == "db.t3.micro"


def test_nat_gateway_always_flagged():
    hcl = """
    resource "aws_nat_gateway" "nat" {
      subnet_id = "subnet-123"
    }
    """
    result = audit_hcl(hcl)
    assert not result.passed
    assert "NEVER free" in result.violations[0].message


def test_variable_instance_type_is_warning_not_violation():
    hcl = """
    resource "aws_instance" "web" {
      ami           = "ami-12345678"
      instance_type = var.instance_type
    }
    """
    result = audit_hcl(hcl)
    assert result.passed          # warnings don't block
    assert len(result.warnings) == 1


def test_gcp_micro_passes_and_sql_flagged():
    hcl = """
    resource "google_compute_instance" "vm" {
      machine_type = "e2-micro"
    }
    resource "google_sql_database_instance" "db" {
      database_version = "POSTGRES_15"
    }
    """
    result = audit_hcl(hcl)
    assert len(result.violations) == 1
    assert result.violations[0].resource_address.startswith("google_sql_database_instance")


def test_unknown_resource_types_ignored():
    hcl = """
    resource "aws_s3_bucket" "assets" {
      bucket = "my-assets"
    }
    """
    result = audit_hcl(hcl)
    assert result.passed
    assert result.findings == []
