from rest_framework import serializers
from .models import StudyMaterial


class StudyMaterialSerializer(serializers.ModelSerializer):
    subject_name = serializers.CharField(source='subject.name', read_only=True)
    chapter_name = serializers.CharField(source='chapter.name', read_only=True)
    download_url = serializers.SerializerMethodField()
    viewer_url = serializers.SerializerMethodField()
    viewer_mode = serializers.SerializerMethodField()
    is_downloadable = serializers.SerializerMethodField()

    class Meta:
        model = StudyMaterial
        fields = [
            'id', 'title', 'description', 'material_type',
            'subject', 'subject_name', 'chapter', 'chapter_name',
            'file_size_bytes', 'download_url', 'viewer_url',
            'viewer_mode', 'is_downloadable', 'created_at'
        ]

    def get_download_url(self, obj):
        # Phase 2 security: PDFs are never downloadable and direct R2 URLs are blocked.
        return ""

    def get_viewer_mode(self, obj):
        return 'STRONG'

    def get_is_downloadable(self, obj):
        return False

    def get_viewer_url(self, obj):
        key = (obj.effective_r2_key or '').strip()
        if not key:
            return None
        return f"/api/materials/{obj.id}/pages/"
